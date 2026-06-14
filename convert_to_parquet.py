"""
Passo 2a — Converte shapefiles/GDB para GeoParquet
Todos os vetores ficam em processed/vectors/<nome>.parquet

Por que GeoParquet?
  - DuckDB Spatial faz ST_Intersects com bbox em <1s sem carregar o arquivo inteiro
  - Compressão snappy reduz SICAR MT de ~7.5 GB para ~1-2 GB
  - Leitura colunar: só carrega as colunas necessárias

Camadas SICAR disponíveis (manual):
  raw/sicar_mt/AREA_IMOVEL.zip       → sicar_area_imovel.parquet  (prioritário)
  raw/sicar_mt/APPS.zip              → sicar_apps.parquet
  raw/sicar_mt/VEGETACAO_NATIVA.zip  → sicar_vegetacao_nativa.parquet
  raw/sicar_mt/HIDROGRAFIA.zip       → sicar_hidrografia.parquet
  raw/sicar_mt/AREA_CONSOLIDADA.zip  → sicar_area_consolidada.parquet
  raw/sicar_mt/USO_RESTRITO.zip      → sicar_uso_restrito.parquet

Uso:
  python convert_to_parquet.py --sicar-all        # todas as camadas SICAR
  python convert_to_parquet.py --sicar AREA_IMOVEL  # camada específica
  python convert_to_parquet.py --all              # SICAR + outras bases
  python convert_to_parquet.py --source prodes_mt  # fonte não-SICAR
"""

import argparse
import logging
import sys
import zipfile
from pathlib import Path

# Forçar UTF-8 no terminal (necessário no Windows com cp1252)
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import geopandas as gpd
from shapely.geometry import box

from config import LOGS_DIR, MT_BBOX, PROCESSED_DIR, RAW_DIR, SOURCES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "convert_vector.log"),
    ],
)
log = logging.getLogger(__name__)

# Camadas SICAR — todas ficam em raw/sicar_mt/
SICAR_LAYERS = {
    "AREA_IMOVEL":           "sicar_area_imovel",
    "APPS":                  "sicar_apps",
    "VEGETACAO_NATIVA":      "sicar_vegetacao_nativa",
    "HIDROGRAFIA":           "sicar_hidrografia",
    "AREA_CONSOLIDADA":      "sicar_area_consolidada",
    "USO_RESTRITO":          "sicar_uso_restrito",
    "RESERVA_LEGAL":         "sicar_reserva_legal",
    "AREA_POUSIO":           "sicar_area_pousio",
    "SERVIDAO_ADMINISTRATIVA": "sicar_servidao_administrativa",
}

SICAR_RAW_DIR = RAW_DIR / "sicar_mt"

# Fontes não-SICAR que o script também processa
OTHER_VECTOR_SOURCES = {
    k: v for k, v in SOURCES.items()
    if v["type"] == "vector" and not v.get("manual")
}

OUT_DIR = PROCESSED_DIR / "vectors"
OUT_DIR.mkdir(parents=True, exist_ok=True)

MT_BOX = box(
    MT_BBOX["min_lon"],
    MT_BBOX["min_lat"],
    MT_BBOX["max_lon"],
    MT_BBOX["max_lat"],
)


def _find_shapefile(directory: Path) -> Path | None:
    shps = list(directory.rglob("*.shp"))
    if not shps:
        return None
    return max(shps, key=lambda p: p.stat().st_size)


def _find_gdb(directory: Path) -> Path | None:
    gdbs = list(directory.rglob("*.gdb"))
    return gdbs[0] if gdbs else None


def _unzip(zip_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    log.info("  Extraindo %s ...", zip_path.name)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(dest_dir)


def _to_parquet(gdf: gpd.GeoDataFrame, out_file: Path, filter_bbox: bool = False) -> Path:
    if gdf.crs is None:
        log.warning("  CRS ausente — assumindo SIRGAS 2000 (EPSG:4674)")
        gdf = gdf.set_crs("EPSG:4674")
    if gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")
        log.info("  Reprojetado para EPSG:4326")

    if filter_bbox:
        before = len(gdf)
        gdf = gdf[gdf.geometry.intersects(MT_BOX)].copy()
        log.info("  Filtrado por bbox MT: %d → %d geometrias", before, len(gdf))

    gdf = gdf[gdf.geometry.notna() & gdf.geometry.is_valid].copy()
    gdf.to_parquet(out_file, compression="snappy", index=False)
    size_mb = out_file.stat().st_size / 1e6
    log.info("  Salvo: %s (%.1f MB, %d registros)", out_file.name, size_mb, len(gdf))
    return out_file


# ── SICAR ──────────────────────────────────────────────────────────────────────

def convert_sicar_layer(layer_name: str) -> Path | None:
    """
    Converte uma camada SICAR.
    layer_name: ex. 'AREA_IMOVEL', 'APPS', etc. (sem .zip)
    """
    out_name = SICAR_LAYERS.get(layer_name)
    if out_name is None:
        log.error("Camada SICAR desconhecida: %s. Opções: %s", layer_name, list(SICAR_LAYERS))
        return None

    zip_path = SICAR_RAW_DIR / f"{layer_name}.zip"
    out_file = OUT_DIR / f"{out_name}.parquet"

    if out_file.exists():
        log.info("GeoParquet já existe, pulando: %s", out_file.name)
        return out_file

    if not zip_path.exists():
        log.error("Zip não encontrado: %s", zip_path)
        log.error("  Baixe de car.gov.br/publico/municipios/downloads (MT) e coloque em: %s", SICAR_RAW_DIR)
        return None

    extract_dir = SICAR_RAW_DIR / f"{layer_name}_extracted"
    if not extract_dir.exists():
        _unzip(zip_path, extract_dir)

    src_path = _find_shapefile(extract_dir) or _find_gdb(extract_dir)
    if src_path is None:
        log.error("Nenhum .shp/.gdb em %s", extract_dir)
        return None

    log.info("Lendo %s (%s) ...", layer_name, src_path.name)
    gdf = gpd.read_file(src_path)
    log.info("  %d geometrias, CRS: %s", len(gdf), gdf.crs)

    return _to_parquet(gdf, out_file, filter_bbox=False)  # SICAR já é de MT


# ── Outras fontes ──────────────────────────────────────────────────────────────

def convert_other_source(name: str, cfg: dict) -> Path | None:
    raw_dir = RAW_DIR / name
    out_file = OUT_DIR / f"{name}.parquet"

    if out_file.exists():
        log.info("GeoParquet já existe, pulando: %s", out_file.name)
        return out_file

    # Extrair zip se necessário
    zip_path = raw_dir / cfg["filename"]
    extract_dir = raw_dir / "extracted"

    if zip_path.exists() and not extract_dir.exists():
        _unzip(zip_path, extract_dir)

    search_dir = extract_dir if extract_dir.exists() else raw_dir
    src_path = _find_shapefile(search_dir) or _find_gdb(search_dir)

    if src_path is None:
        log.error("Nenhum .shp/.gdb em %s — rode download_bases.py primeiro", search_dir)
        return None

    log.info("Lendo %s (%s) ...", name, src_path.name)
    gdf = gpd.read_file(src_path)
    log.info("  %d geometrias, CRS: %s", len(gdf), gdf.crs)

    national = {"ana_hidrografia", "funai_ti", "cnuc_uc"}
    return _to_parquet(gdf, out_file, filter_bbox=(name in national))


# ── Validação ──────────────────────────────────────────────────────────────────

def validate_parquet(path: Path) -> None:
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    result = con.execute(
        f"SELECT COUNT(*) as n FROM read_parquet('{path}')"
    ).fetchone()
    log.info("  Validação DuckDB: %d registros em %s", result[0], path.name)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Converte vetores para GeoParquet — CAR Doutor")

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--all", action="store_true", help="Todas as camadas SICAR + outras bases")
    mode.add_argument("--sicar-all", action="store_true", help="Todas as camadas SICAR")
    mode.add_argument("--sicar", choices=list(SICAR_LAYERS), metavar="CAMADA",
                      help=f"Camada SICAR específica: {list(SICAR_LAYERS)}")
    mode.add_argument("--source", choices=list(OTHER_VECTOR_SOURCES), metavar="FONTE",
                      help="Fonte não-SICAR específica")

    parser.add_argument("--validate", action="store_true", help="Valida com DuckDB após conversão")
    args = parser.parse_args()

    results = []

    if args.sicar:
        log.info("─── SICAR: %s", args.sicar)
        out = convert_sicar_layer(args.sicar)
        if out:
            results.append(out)

    elif args.source:
        log.info("─── Fonte: %s", args.source)
        out = convert_other_source(args.source, OTHER_VECTOR_SOURCES[args.source])
        if out:
            results.append(out)

    elif args.sicar_all or args.all:
        for layer in SICAR_LAYERS:
            log.info("─── SICAR: %s", layer)
            out = convert_sicar_layer(layer)
            if out:
                results.append(out)

        if args.all:
            for name, cfg in OTHER_VECTOR_SOURCES.items():
                log.info("─── Fonte: %s", name)
                out = convert_other_source(name, cfg)
                if out:
                    results.append(out)

    if args.validate:
        for path in results:
            validate_parquet(path)

    log.info("Conversão concluída. %d arquivo(s) em: %s", len(results), OUT_DIR)


if __name__ == "__main__":
    main()
