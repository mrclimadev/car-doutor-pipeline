"""
Passo 1 — Download das bases geoespaciais
Executa antes do hackathon (pode levar horas).
Uso: python download_bases.py [--source NOME] [--all]
"""

import argparse
import hashlib
import logging
import sys
import time
import zipfile
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import boto3
import requests
from botocore import UNSIGNED
from botocore.config import Config
from tqdm import tqdm

from config import LOGS_DIR, MT_BBOX, RAW_DIR, SOURCES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "download.log"),
    ],
)
log = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024 * 8  # 8 MB
TIMEOUT = (10, 120)             # (connect, read) seconds
MAX_RETRIES = 3


def _http_download(url: str, dest: Path) -> Path:
    """Download HTTP/HTTPS com barra de progresso e retry."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with requests.get(url, stream=True, timeout=TIMEOUT) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", 0))
                with open(dest, "wb") as f, tqdm(
                    total=total,
                    unit="B",
                    unit_scale=True,
                    desc=dest.name,
                    leave=False,
                ) as bar:
                    for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                        f.write(chunk)
                        bar.update(len(chunk))
            return dest
        except Exception as exc:
            log.warning("Tentativa %d/%d falhou: %s", attempt, MAX_RETRIES, exc)
            if attempt == MAX_RETRIES:
                raise
            time.sleep(5 * attempt)


def _s3_public_download(bucket: str, prefix: str, dest_dir: Path) -> list[Path]:
    """
    Download de bucket S3 público (sem credenciais).
    Usado para Copernicus DEM GLO-30.
    Filtra tiles pelo bounding box de MT.
    """
    s3 = boto3.client("s3", config=Config(signature_version=UNSIGNED), region_name="eu-central-1")
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Tiles Copernicus: padrão Copernicus_DSM_COG_30_S{lat:02d}_00_W{lon:03d}_00_DEM/
    downloaded = []
    lats = range(abs(int(MT_BBOX["max_lat"])), abs(int(MT_BBOX["min_lat"])) + 1)
    lons = range(abs(int(MT_BBOX["min_lon"])), abs(int(MT_BBOX["max_lon"])) + 1)

    for lat in lats:
        for lon in lons:
            tile_key = (
                f"Copernicus_DSM_COG_30_S{lat:02d}_00_W{lon:03d}_00_DEM/"
                f"Copernicus_DSM_COG_30_S{lat:02d}_00_W{lon:03d}_00_DEM.tif"
            )
            dest_file = dest_dir / f"dem_S{lat:02d}_W{lon:03d}.tif"
            if dest_file.exists():
                log.info("DEM tile já existe: %s", dest_file.name)
                downloaded.append(dest_file)
                continue
            try:
                log.info("Baixando tile DEM: %s", tile_key)
                s3.download_file(bucket, tile_key, str(dest_file))
                downloaded.append(dest_file)
            except s3.exceptions.ClientError:
                pass  # tile não existe para esta coordenada (oceano/fora de cobertura)

    return downloaded


def _unzip(zip_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(dest_dir)
    log.info("Extraído: %s → %s", zip_path.name, dest_dir)


def download_source(name: str, cfg: dict) -> None:
    dest_raw = RAW_DIR / name
    dest_raw.mkdir(parents=True, exist_ok=True)

    if cfg.get("manual"):
        log.warning(
            "⚠  DOWNLOAD MANUAL necessário para '%s':\n"
            "   Acesse %s\n"
            "   Clique em 'Mato Grosso (MT)' e salve em: %s",
            name,
            cfg["url"],
            dest_raw,
        )
        return

    dest_file = dest_raw / cfg["filename"]

    if cfg.get("s3_source"):
        # Copernicus DEM via S3 público
        bucket = "copernicus-dem-30m"
        _s3_public_download(bucket, "", dest_raw / "tiles")
        return

    if dest_file.exists():
        log.info("Já existe, pulando: %s", dest_file)
    else:
        log.info("Baixando %s → %s", name, dest_file)
        _http_download(cfg["url"], dest_file)
        log.info("Download concluído: %s (%.1f MB)", dest_file.name, dest_file.stat().st_size / 1e6)

    # Extrair .zip automaticamente
    if dest_file.suffix == ".zip":
        extract_dir = dest_raw / "extracted"
        if not extract_dir.exists():
            _unzip(dest_file, extract_dir)


def main():
    parser = argparse.ArgumentParser(description="Download bases geoespaciais — CAR Doutor")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Baixar todas as bases")
    group.add_argument("--source", choices=list(SOURCES.keys()), help="Baixar fonte específica")
    args = parser.parse_args()

    targets = list(SOURCES.items()) if args.all else [(args.source, SOURCES[args.source])]

    log.info("Iniciando download de %d fonte(s)", len(targets))
    for name, cfg in targets:
        log.info("─── %s: %s", name, cfg["description"])
        try:
            download_source(name, cfg)
        except Exception as exc:
            log.error("ERRO em %s: %s", name, exc)

    log.info("Pipeline de download finalizado. Arquivos em: %s", RAW_DIR)
    _print_manual_instructions()


def _print_manual_instructions():
    manual = [n for n, c in SOURCES.items() if c.get("manual")]
    if not manual:
        return
    print("\n" + "=" * 60)
    print("ATENÇÃO: Os seguintes downloads precisam ser feitos MANUALMENTE:")
    for name in manual:
        cfg = SOURCES[name]
        print(f"\n  [{name}] {cfg['description']}")
        print(f"  URL: {cfg['url']}")
        print(f"  Salvar em: {RAW_DIR / name / cfg['filename']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
