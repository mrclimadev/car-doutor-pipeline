"""
Passo 2a — Converte shapefiles SICAR para GeoParquet por estado

Estrutura de pastas:
  raw/sicar_<uf>/          ← ZIPs baixados de car.gov.br (manual)
  processed/<uf>/vectors/  ← GeoParquets prontos para o backend

Uso:
  python convert_to_parquet.py --estado MT --sicar-all
  python convert_to_parquet.py --estado DF --sicar-all
  python convert_to_parquet.py --estado MT --sicar AREA_IMOVEL
  python convert_to_parquet.py --estado MT --all          # SICAR + bases nacionais
  python convert_to_parquet.py --estado MT --sicar-all --validate
"""

import argparse
import logging
import sys
import zipfile
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import geopandas as gpd
from shapely.geometry import box

from config import (
    ESTADOS, LOGS_DIR, NATIONAL_SOURCES, RAW_DIR,
    SICAR_LAYERS, processed_dir, raw_dir,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "convert_vector.log"),
    ],
)
log = logging.getLogger(__name__)


def _find_shapefile(directory: Path) -> Path | None:
    shps = list(directory.rglob("*.shp"))
    return max(shps, key=lambda p: p.stat().st_size) if shps else None


def _find_gdb(directory: Path) -> Path | None:
    gdbs = list(directory.rglob("*.gdb"))
    return gdbs[0] if gdbs else None


def _unzip(zip_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    log.info("  Extraindo %s ...", zip_path.name)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(dest_dir)


def _to_parquet(gdf: gpd.GeoDataFrame, out_file: Path, clip_box=None) -> Path:
    if gdf.crs is None:
        log.warning("  CRS ausente — assumindo SIRGAS 2000 (EPSG:4674)")
        gdf = gdf.set_crs("EPSG:4674")
    if gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")
        log.info("  Reprojetado para EPSG:4326")

    if clip_box is not None:
        before = len(gdf)
        gdf = gdf[gdf.geometry.intersects(clip_box)].copy()
        log.info("  Filtrado por bbox: %d → %d geometrias", before, len(gdf))

    gdf = gdf[gdf.geometry.notna() & gdf.geometry.is_valid].copy()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(out_file, compression="snappy", index=False)
    size_mb = out_file.stat().st_size / 1e6
    log.info("  Salvo: %s (%.1f MB, %d registros)", out_file.name, size_mb, len(gdf))
    return out_file


# ── SICAR ──────────────────────────────────────────────────────────────────────

def convert_sicar_layer(layer_name: str, uf: str) -> Path | None:
    if layer_name not in SICAR_LAYERS:
        log.error("Camada desconhecida: %s. Opções: %s", layer_name, list(SICAR_LAYERS))
        return None

    out_name, _ = SICAR_LAYERS[layer_name]
    sicar_raw  = raw_dir(uf)
    out_file   = processed_dir(uf) / f"{out_name}.parquet"

    if out_file.exists():
        log.info("Já existe, pulando: %s", out_file)
        return out_file

    zip_path = sicar_raw / f"{layer_name}.zip"
    if not zip_path.exists():
        log.error("ZIP não encontrado: %s", zip_path)
        log.error("  Extraia os arquivos do SICAR-%s em: %s", uf, sicar_raw)
        return None

    extract_dir = sicar_raw / f"{layer_name}_extracted"
    if not extract_dir.exists():
        _unzip(zip_path, extract_dir)

    src = _find_shapefile(extract_dir) or _find_gdb(extract_dir)
    if src is None:
        log.error("Nenhum .shp/.gdb em %s", extract_dir)
        return None

    log.info("Lendo %s/%s (%s) ...", uf, layer_name, src.name)
    gdf = gpd.read_file(src)
    log.info("  %d geometrias, CRS: %s", len(gdf), gdf.crs)
    # SICAR já é filtrado por estado — sem clip_box
    return _to_parquet(gdf, out_file)


# ── Bases nacionais (filtradas por bbox do estado) ────────────────────────────

def convert_national_source(name: str, uf: str) -> Path | None:
    cfg      = NATIONAL_SOURCES[name]
    src_dir  = RAW_DIR / name
    out_file = processed_dir(uf) / f"{name}.parquet"

    if out_file.exists():
        log.info("Já existe, pulando: %s", out_file)
        return out_file

    zip_path    = src_dir / cfg["filename"]
    extract_dir = src_dir / "extracted"
    if zip_path.exists() and not extract_dir.exists():
        _unzip(zip_path, extract_dir)

    search = extract_dir if extract_dir.exists() else src_dir
    src = _find_shapefile(search) or _find_gdb(search)
    if src is None:
        log.error("Nenhum .shp/.gdb em %s — rode download_bases.py primeiro", search)
        return None

    log.info("Lendo %s (filtrando para %s) ...", name, uf)
    gdf = gpd.read_file(src)
    bbox  = ESTADOS[uf]["bbox"]
    clip  = box(bbox["min_lon"], bbox["min_lat"], bbox["max_lon"], bbox["max_lat"])
    return _to_parquet(gdf, out_file, clip_box=clip)


# ── Validação ──────────────────────────────────────────────────────────────────

def validate_parquet(path: Path) -> None:
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    result = con.execute(f"SELECT COUNT(*) FROM read_parquet('{path}')").fetchone()
    log.info("  DuckDB OK: %d registros em %s", result[0], path.name)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Converte SICAR → GeoParquet — CAR Doutor")

    parser.add_argument(
        "--estado", required=True, choices=list(ESTADOS),
        help="UF a processar (ex: MT, DF, PA, GO)",
    )

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--all",       action="store_true", help="SICAR + bases nacionais")
    mode.add_argument("--sicar-all", action="store_true", help="Todas as camadas SICAR")
    mode.add_argument("--sicar",     choices=list(SICAR_LAYERS), metavar="CAMADA",
                      help=f"Camada específica: {list(SICAR_LAYERS)}")
    mode.add_argument("--national",  choices=list(NATIONAL_SOURCES), metavar="FONTE",
                      help="Base nacional específica (filtrada por bbox do estado)")

    parser.add_argument("--validate", action="store_true", help="Valida com DuckDB após conversão")
    parser.add_argument("--force",    action="store_true", help="Reprocessa mesmo se parquet já existir")
    args = parser.parse_args()

    uf = args.estado.upper()
    out_dir = processed_dir(uf)
    log.info("Estado: %s → saída em %s", uf, out_dir)

    results = []

    if args.sicar:
        out = convert_sicar_layer(args.sicar, uf)
        if out: results.append(out)

    elif args.national:
        out = convert_national_source(args.national, uf)
        if out: results.append(out)

    elif args.sicar_all or args.all:
        for layer in sorted(SICAR_LAYERS, key=lambda k: SICAR_LAYERS[k][1]):
            out = convert_sicar_layer(layer, uf)
            if out: results.append(out)

        if args.all:
            for name in NATIONAL_SOURCES:
                out = convert_national_source(name, uf)
                if out: results.append(out)

    if args.validate:
        for path in results:
            validate_parquet(path)

    log.info("Concluído. %d arquivo(s) em: %s", len(results), out_dir)


if __name__ == "__main__":
    main()
