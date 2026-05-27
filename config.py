"""
Configurações centrais do pipeline de dados — CAR Doutor
Estado piloto: Mato Grosso (MT)
"""

import os
from pathlib import Path

# ── Diretórios locais ──────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
RAW_DIR = BASE_DIR / "raw"          # downloads originais
PROCESSED_DIR = BASE_DIR / "processed"  # GeoParquet / COG prontos
LOGS_DIR = BASE_DIR / "logs"

for d in [RAW_DIR, PROCESSED_DIR, LOGS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ── AWS ────────────────────────────────────────────────────────────────────────
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
S3_BUCKET = os.getenv("S3_BUCKET", "car-doutor-geodata")
S3_PREFIX = "bases/mt"   # todas as bases ficam sob este prefixo

# ── Estado piloto ──────────────────────────────────────────────────────────────
ESTADO = "MT"
ESTADO_NOME = "mato_grosso"

# ── URLs de download ───────────────────────────────────────────────────────────
SOURCES = {
    # SICAR — 6 camadas baixadas manualmente de car.gov.br/publico/municipios/downloads
    # Cada camada é um zip separado com shapefile dentro
    "sicar_area_imovel": {
        "filename": "AREA_IMOVEL.zip",
        "type": "vector",
        "description": "SICAR MT — Polígono do imóvel rural (entrada principal)",
        "manual": True,
        "priority": 1,  # camada mais importante — processa primeiro
    },
    "sicar_apps": {
        "filename": "APPS.zip",
        "type": "vector",
        "description": "SICAR MT — APP declarada pelo produtor",
        "manual": True,
        "priority": 2,
    },
    "sicar_vegetacao_nativa": {
        "filename": "VEGETACAO_NATIVA.zip",
        "type": "vector",
        "description": "SICAR MT — Vegetação nativa / Reserva Legal declarada",
        "manual": True,
        "priority": 2,
    },
    "sicar_hidrografia": {
        "filename": "HIDROGRAFIA.zip",
        "type": "vector",
        "description": "SICAR MT — Hidrografia declarada pelo produtor",
        "manual": True,
        "priority": 3,
    },
    "sicar_area_consolidada": {
        "filename": "AREA_CONSOLIDADA.zip",
        "type": "vector",
        "description": "SICAR MT — Área consolidada (Art. 61-A Código Florestal)",
        "manual": True,
        "priority": 3,
    },
    "sicar_uso_restrito": {
        "filename": "USO_RESTRITO.zip",
        "type": "vector",
        "description": "SICAR MT — Uso restrito",
        "manual": True,
        "priority": 4,
    },

    # MapBiomas — uso e cobertura 2023 (último ano disponível, 30m)
    # Arquivo: collection9/mapbiomas-brazil-collection-90-mato-grosso-2023.tif
    "mapbiomas_mt_2023": {
        "url": (
            "https://storage.googleapis.com/mapbiomas-public/initiatives/brazil/"
            "collection_9/lclu/coverage/"
            "mapbiomas-brazil-collection-90-mato-grosso-2023.tif"
        ),
        "filename": "mapbiomas_mt_2023.tif",
        "type": "raster",
        "description": "MapBiomas Col.9 — uso/cobertura MT 2023",
        "manual": False,
    },

    # PRODES — desmatamento anual MT (shapefile acumulado)
    "prodes_mt": {
        "url": (
            "https://terrabrasilis.dgi.inpe.br/geoserver/prodes-legal-amz/wfs?"
            "service=WFS&version=2.0.0&request=GetFeature"
            "&typeNames=prodes-legal-amz:yearly_deforestation_biome"
            "&CQL_FILTER=state%3D%27MT%27"
            "&outputFormat=SHAPE-ZIP"
        ),
        "filename": "prodes_mt.zip",
        "type": "vector",
        "description": "PRODES Amazônia — desmatamento MT (acumulado)",
        "manual": False,
    },

    # DETER — alertas recentes MT
    "deter_mt": {
        "url": (
            "https://terrabrasilis.dgi.inpe.br/geoserver/deter-amz/wfs?"
            "service=WFS&version=2.0.0&request=GetFeature"
            "&typeNames=deter-amz:deter_public"
            "&CQL_FILTER=state%3D%27MT%27"
            "&outputFormat=SHAPE-ZIP"
        ),
        "filename": "deter_mt.zip",
        "type": "vector",
        "description": "DETER Amazônia — alertas MT",
        "manual": False,
    },

    # ANA Hidrografia — rios e nascentes (base nacional, filtrar MT)
    "ana_hidrografia": {
        "url": (
            "https://metadados.snirh.gov.br/geonetwork/srv/api/records/"
            "9075db7d-3c60-42a6-9db4-f4b0c9c7c5d2/attachments/"
            "HidroTrecho_GDB.zip"
        ),
        "filename": "ana_hidrografia.zip",
        "type": "vector",
        "description": "ANA — hidrografia nacional (trecho)",
        "manual": False,
        "note": "Base nacional — filtrar por bbox MT após download",
    },

    # Terras Indígenas — FUNAI (nacional, filtrar MT)
    "funai_ti": {
        "url": (
            "https://geoserver.funai.gov.br/geoserver/Funai/wfs?"
            "service=WFS&version=1.0.0&request=GetFeature"
            "&typeName=Funai:tis_poligonais&outputFormat=SHAPE-ZIP"
        ),
        "filename": "funai_ti.zip",
        "type": "vector",
        "description": "FUNAI — Terras Indígenas homologadas (nacional)",
        "manual": False,
    },

    # Unidades de Conservação — MMA/CNUC (nacional)
    "cnuc_uc": {
        "url": (
            "https://dados.mma.gov.br/dataset/44b6dc8a-dc82-4a84-8d95-"
            "1a9e7b0a4d2f/resource/fed408c2-5c63-4d54-8f7e-"
            "3c4e60b9c7d1/download/cnuc_2024.zip"
        ),
        "filename": "cnuc_uc.zip",
        "type": "vector",
        "description": "MMA/CNUC — Unidades de Conservação (nacional)",
        "manual": False,
        "note": "Baixar direto do portal dados.gov.br se URL mudar",
    },

    # Copernicus DEM GLO-30 — via AWS Open Data
    # Cobertura MT: tiles entre S8–S18, W044–W062
    "copernicus_dem": {
        "url": "s3://copernicus-dem-30m/",
        "filename": "copernicus_dem_mt/",
        "type": "raster",
        "description": "Copernicus DEM GLO-30 (30m) — tiles MT",
        "manual": False,
        "s3_source": True,
        "note": "Baixar tiles via AWS S3 público (sem credenciais)",
    },
}

# ── Bounding box de Mato Grosso ────────────────────────────────────────────────
# Para filtrar bases nacionais e selecionar tiles do DEM
MT_BBOX = {
    "min_lon": -61.7,
    "max_lon": -50.2,
    "min_lat": -18.1,
    "max_lat": -7.3,
}
