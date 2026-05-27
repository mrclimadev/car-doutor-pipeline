"""
Passo 3 — Upload dos arquivos processados para S3
Mantém o mesmo layout de prefixo definido em config.py:
  s3://{S3_BUCKET}/bases/mt/vectors/<nome>.parquet
  s3://{S3_BUCKET}/bases/mt/rasters/<nome>.cog.tif

A Lambda lê diretamente do S3 usando:
  - geopandas.read_parquet(s3://...)  para vetores
  - rasterio.open(s3://...)           para COG (leitura parcial por window)

Uso:
  python upload_to_s3.py --all
  python upload_to_s3.py --dir vectors
  python upload_to_s3.py --file processed/vectors/sicar_mt.parquet
"""

import argparse
import logging
import os
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from tqdm import tqdm

from config import AWS_REGION, LOGS_DIR, PROCESSED_DIR, S3_BUCKET, S3_PREFIX

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "upload.log"),
    ],
)
log = logging.getLogger(__name__)

CONTENT_TYPES = {
    ".parquet": "application/octet-stream",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".geojson": "application/geo+json",
}


def _s3_key(local_path: Path) -> str:
    """Mapeia caminho local para chave S3."""
    # processed/vectors/foo.parquet → bases/mt/vectors/foo.parquet
    rel = local_path.relative_to(PROCESSED_DIR)
    return f"{S3_PREFIX}/{rel.as_posix()}"


def upload_file(s3_client, local_path: Path, bucket: str, dry_run: bool = False) -> bool:
    key = _s3_key(local_path)
    size_mb = local_path.stat().st_size / 1e6
    content_type = CONTENT_TYPES.get(local_path.suffix, "application/octet-stream")

    if dry_run:
        log.info("[DRY-RUN] Enviaria: %s → s3://%s/%s (%.1f MB)", local_path.name, bucket, key, size_mb)
        return True

    log.info("Enviando: %s → s3://%s/%s", local_path.name, bucket, key)

    try:
        file_size = local_path.stat().st_size
        with tqdm(total=file_size, unit="B", unit_scale=True, desc=local_path.name, leave=False) as bar:
            s3_client.upload_file(
                str(local_path),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": content_type,
                    # Sem ACL público — acesso via IAM role da Lambda
                },
                Callback=lambda bytes_transferred: bar.update(bytes_transferred),
            )
        log.info("  OK: s3://%s/%s (%.1f MB)", bucket, key, size_mb)
        return True
    except ClientError as exc:
        log.error("ERRO no upload de %s: %s", local_path.name, exc)
        return False


def list_processed_files(subdir: str | None = None) -> list[Path]:
    base = PROCESSED_DIR / subdir if subdir else PROCESSED_DIR
    if not base.exists():
        return []
    return [p for p in base.rglob("*") if p.is_file() and p.suffix in CONTENT_TYPES]


def check_bucket_exists(s3_client, bucket: str) -> bool:
    try:
        s3_client.head_bucket(Bucket=bucket)
        return True
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code == "404":
            log.error("Bucket não existe: %s", bucket)
        elif code == "403":
            log.error("Sem permissão para acessar bucket: %s", bucket)
        return False


def create_bucket_if_not_exists(s3_client, bucket: str, region: str) -> None:
    try:
        s3_client.head_bucket(Bucket=bucket)
        log.info("Bucket já existe: %s", bucket)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "404":
            log.info("Criando bucket: %s (região: %s)", bucket, region)
            kwargs = {"Bucket": bucket}
            # us-east-1 não aceita LocationConstraint
            if region != "us-east-1":
                kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
            s3_client.create_bucket(**kwargs)

            # Bloquear acesso público (boa prática — Lambda acessa via IAM)
            s3_client.put_public_access_block(
                Bucket=bucket,
                PublicAccessBlockConfiguration={
                    "BlockPublicAcls": True,
                    "IgnorePublicAcls": True,
                    "BlockPublicPolicy": True,
                    "RestrictPublicBuckets": True,
                },
            )
            log.info("Bucket criado com acesso público bloqueado.")


def main():
    parser = argparse.ArgumentParser(description="Upload de geodata processado para S3")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Upload de todos os arquivos processados")
    group.add_argument("--dir", choices=["vectors", "rasters"], help="Upload de um subdiretório")
    group.add_argument("--file", type=Path, help="Upload de arquivo específico")
    parser.add_argument("--dry-run", action="store_true", help="Lista o que seria enviado sem enviar")
    parser.add_argument("--create-bucket", action="store_true", help="Cria o bucket S3 se não existir")
    args = parser.parse_args()

    s3 = boto3.client("s3", region_name=AWS_REGION)

    if args.create_bucket:
        create_bucket_if_not_exists(s3, S3_BUCKET, AWS_REGION)
    elif not args.dry_run:
        if not check_bucket_exists(s3, S3_BUCKET):
            log.error("Use --create-bucket para criar o bucket, ou verifique as credenciais AWS.")
            return

    if args.file:
        files = [args.file]
    elif args.dir:
        files = list_processed_files(args.dir)
    else:
        files = list_processed_files()

    if not files:
        log.warning("Nenhum arquivo encontrado para upload.")
        return

    log.info("%d arquivo(s) para processar", len(files))
    success = sum(upload_file(s3, f, S3_BUCKET, dry_run=args.dry_run) for f in files)
    log.info("Upload concluído: %d/%d arquivos", success, len(files))

    if not args.dry_run:
        print(f"\nBucket: s3://{S3_BUCKET}/{S3_PREFIX}/")
        print("Para verificar: aws s3 ls s3://{}/{}/".format(S3_BUCKET, S3_PREFIX))


if __name__ == "__main__":
    main()
