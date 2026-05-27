"""
Passo 2b — Converte rasters para Cloud-Optimized GeoTIFF (COG)
Fontes: MapBiomas MT, Copernicus DEM tiles

Por que COG?
  - Internamente organizado com overviews (pirâmides) e tiles internos
  - rasterio.open() com window= lê APENAS o recorte geográfico necessário
  - Não precisa baixar o arquivo inteiro para analisar uma propriedade de 50ha
  - Compatível com leitura direta de S3 (s3://bucket/arquivo.tif)

Uso: python convert_to_cog.py [--source NOME] [--all]
"""

import argparse
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import rasterio
from rasterio.enums import Resampling
from rasterio.shutil import copy as rio_copy

from config import LOGS_DIR, MT_BBOX, PROCESSED_DIR, RAW_DIR, SOURCES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "convert_raster.log"),
    ],
)
log = logging.getLogger(__name__)

RASTER_SOURCES = {k: v for k, v in SOURCES.items() if v["type"] == "raster"}
OUT_DIR = PROCESSED_DIR / "rasters"
OUT_DIR.mkdir(parents=True, exist_ok=True)

COG_PROFILE = {
    "driver": "GTiff",
    "compress": "deflate",
    "predictor": 2,
    "tiled": True,
    "blockxsize": 512,
    "blockysize": 512,
    "interleave": "pixel",
}

OVERVIEW_LEVELS = [2, 4, 8, 16, 32, 64]


def _build_overviews(src_path: Path) -> None:
    """Adiciona overviews (pirâmides) ao raster para leitura em múltiplas resoluções."""
    with rasterio.open(src_path, "r+") as ds:
        ds.build_overviews(OVERVIEW_LEVELS, Resampling.average)
        ds.update_tags(ns="rio_overview", resampling="average")
    log.info("  Overviews adicionados: %s", [f"1/{l}" for l in OVERVIEW_LEVELS])


def convert_to_cog(src_path: Path, dest_path: Path) -> Path:
    """
    Converte qualquer GeoTIFF para COG.
    Fluxo: original → tmp com overviews → COG final (copy com COPY_SRC_OVERVIEWS=YES)
    """
    if dest_path.exists():
        log.info("COG já existe, pulando: %s", dest_path.name)
        return dest_path

    log.info("Convertendo para COG: %s", src_path.name)

    with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        # Copia para tmp (permite modificação para adicionar overviews)
        with rasterio.open(src_path) as src:
            profile = src.profile.copy()
            profile.update(COG_PROFILE)
            with rasterio.open(tmp_path, "w", **profile) as dst:
                for i in range(1, src.count + 1):
                    dst.write(src.read(i), i)

        _build_overviews(tmp_path)

        # Gera COG final com overviews embutidos
        rio_copy(
            tmp_path,
            dest_path,
            copy_src_overviews=True,
            **COG_PROFILE,
        )

        size_mb = dest_path.stat().st_size / 1e6
        log.info("COG salvo: %s (%.1f MB)", dest_path.name, size_mb)
    finally:
        tmp_path.unlink(missing_ok=True)

    return dest_path


def merge_dem_tiles(tiles_dir: Path, out_path: Path) -> Path:
    """
    Faz merge dos tiles do Copernicus DEM para MT e converte para COG único.
    Usa gdal_merge via subprocess (necessário GDAL instalado).
    """
    if out_path.exists():
        log.info("DEM merged já existe, pulando: %s", out_path.name)
        return out_path

    tiles = list(tiles_dir.glob("*.tif"))
    if not tiles:
        log.error("Nenhum tile DEM encontrado em %s", tiles_dir)
        return None

    log.info("Merging %d tiles DEM ...", len(tiles))

    with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    tile_paths = [str(t) for t in tiles]
    cmd = ["gdal_merge.py", "-o", str(tmp_path), "-co", "COMPRESS=DEFLATE"] + tile_paths
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        log.error("gdal_merge falhou:\n%s", result.stderr)
        tmp_path.unlink(missing_ok=True)
        return None

    log.info("Tiles mergeados, convertendo para COG ...")
    convert_to_cog(tmp_path, out_path)
    tmp_path.unlink(missing_ok=True)
    return out_path


def validate_cog(path: Path) -> None:
    """Verifica se o arquivo é um COG válido usando gdal_sieve."""
    try:
        result = subprocess.run(
            ["python", "-m", "cogeo_mosaic.scripts", "validate", str(path)],
            capture_output=True, text=True
        )
        log.info("  Validação COG: %s", result.stdout.strip() or "OK")
    except FileNotFoundError:
        # cogeo_mosaic não instalado, validar manualmente
        with rasterio.open(path) as ds:
            profile = ds.profile
            overviews = ds.overviews(1)
            log.info(
                "  Perfil: %s | Overviews: %s | Tiled: %s",
                {k: profile[k] for k in ["compress", "tiled", "blockxsize"]},
                overviews,
                profile.get("tiled"),
            )


def convert_mapbiomas(cfg: dict) -> None:
    src = RAW_DIR / "mapbiomas_mt_2023" / cfg["filename"]
    dest = OUT_DIR / "mapbiomas_mt_2023.cog.tif"
    if src.exists():
        convert_to_cog(src, dest)
    else:
        log.error("Arquivo não encontrado: %s — rode download_bases.py primeiro", src)


def convert_dem(cfg: dict) -> None:
    tiles_dir = RAW_DIR / "copernicus_dem" / "tiles"
    dest = OUT_DIR / "dem_mt_merged.cog.tif"
    if tiles_dir.exists():
        merge_dem_tiles(tiles_dir, dest)
    else:
        log.error("Tiles DEM não encontrados em %s", tiles_dir)


CONVERTERS = {
    "mapbiomas_mt_2023": convert_mapbiomas,
    "copernicus_dem": convert_dem,
}


def main():
    parser = argparse.ArgumentParser(description="Converte rasters para COG")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true")
    group.add_argument("--source", choices=list(RASTER_SOURCES.keys()))
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()

    targets = list(RASTER_SOURCES.items()) if args.all else [(args.source, RASTER_SOURCES[args.source])]

    for name, cfg in targets:
        log.info("─── Processando raster: %s", name)
        converter = CONVERTERS.get(name)
        if converter:
            converter(cfg)
        else:
            log.warning("Sem conversor implementado para: %s", name)

        if args.validate:
            expected = OUT_DIR / f"{name}.cog.tif"
            if expected.exists():
                validate_cog(expected)

    log.info("Conversão raster concluída. Arquivos em: %s", OUT_DIR)


if __name__ == "__main__":
    main()
