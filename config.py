"""
Configurações centrais do pipeline de dados — CAR Doutor
Suporte a múltiplos estados: MT, DF, PA, GO, ...
"""

import os
from pathlib import Path

# ── Diretórios locais ──────────────────────────────────────────────────────────
BASE_DIR      = Path(__file__).parent
RAW_DIR       = BASE_DIR / "raw"
PROCESSED_DIR = BASE_DIR / "processed"
LOGS_DIR      = BASE_DIR / "logs"

for d in [RAW_DIR, PROCESSED_DIR, LOGS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ── AWS ────────────────────────────────────────────────────────────────────────
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
S3_BUCKET  = os.getenv("S3_BUCKET", "car-doutor-geodata")

# ── Estados suportados ─────────────────────────────────────────────────────────
# Estrutura de pastas:
#   raw/sicar_<uf>/          ← ZIPs baixados de car.gov.br (manual)
#   processed/<uf>/vectors/  ← GeoParquets prontos para o backend
#   s3://car-doutor-geodata/bases/<uf>/vectors/  (produção)
ESTADOS = {
    "MT": {
        "nome":    "mato_grosso",
        "regiao":  "centro-oeste",
        "bbox":    {"min_lon": -61.7, "max_lon": -50.2, "min_lat": -18.1, "max_lat": -7.3},
    },
    "DF": {
        "nome":    "distrito_federal",
        "regiao":  "centro-oeste",
        "bbox":    {"min_lon": -48.3, "max_lon": -47.3, "min_lat": -16.1, "max_lat": -15.5},
    },
    "PA": {
        "nome":    "para",
        "regiao":  "norte",
        "bbox":    {"min_lon": -58.5, "max_lon": -46.0, "min_lat": -10.0, "max_lat":  2.5},
    },
    "GO": {
        "nome":    "goias",
        "regiao":  "centro-oeste",
        "bbox":    {"min_lon": -53.3, "max_lon": -45.9, "min_lat": -19.5, "max_lat": -12.4},
    },
}

def raw_dir(uf: str) -> Path:
    """Pasta onde ficam os ZIPs brutos do SICAR para um estado."""
    return RAW_DIR / f"sicar_{uf.lower()}"

def processed_dir(uf: str) -> Path:
    """Pasta onde ficam os parquets processados para um estado."""
    return PROCESSED_DIR / uf.lower() / "vectors"

def s3_prefix(uf: str) -> str:
    """Prefixo S3 para um estado."""
    return f"bases/{uf.lower()}/vectors"

# ── Camadas SICAR (nome do ZIP → nome do parquet) ─────────────────────────────
SICAR_LAYERS = {
    "AREA_IMOVEL":            ("sicar_area_imovel",            1),
    "APPS":                   ("sicar_apps",                    2),
    "VEGETACAO_NATIVA":       ("sicar_vegetacao_nativa",        2),
    "RESERVA_LEGAL":          ("sicar_reserva_legal",           2),
    "HIDROGRAFIA":            ("sicar_hidrografia",             3),
    "AREA_CONSOLIDADA":       ("sicar_area_consolidada",        3),
    "USO_RESTRITO":           ("sicar_uso_restrito",            4),
    "AREA_POUSIO":            ("sicar_area_pousio",             5),
    "SERVIDAO_ADMINISTRATIVA":("sicar_servidao_administrativa", 5),
}

# ── Fontes nacionais/regionais (não-SICAR) ────────────────────────────────────
NATIONAL_SOURCES = {
    "funai_ti": {
        "url": (
            "https://geoserver.funai.gov.br/geoserver/Funai/wfs?"
            "service=WFS&version=1.0.0&request=GetFeature"
            "&typeName=Funai:tis_poligonais&outputFormat=SHAPE-ZIP"
        ),
        "filename": "funai_ti.zip",
        "description": "FUNAI — Terras Indígenas homologadas (nacional)",
    },
    "cnuc_uc": {
        "url": (
            "https://dados.mma.gov.br/dataset/44b6dc8a-dc82-4a84-8d95-"
            "1a9e7b0a4d2f/resource/fed408c2-5c63-4d54-8f7e-"
            "3c4e60b9c7d1/download/cnuc_2024.zip"
        ),
        "filename": "cnuc_uc.zip",
        "description": "MMA/CNUC — Unidades de Conservação (nacional)",
    },
    "ana_hidrografia": {
        "url": (
            "https://metadados.snirh.gov.br/geonetwork/srv/api/records/"
            "9075db7d-3c60-42a6-9db4-f4b0c9c7c5d2/attachments/"
            "HidroTrecho_GDB.zip"
        ),
        "filename": "ana_hidrografia.zip",
        "description": "ANA — hidrografia nacional (trecho)",
    },
}
