# CAR Doutor — Pipeline de Dados

Pipeline que baixa, converte e publica os dados geoespaciais usados pelo backend do CAR Doutor.

**Fontes de dados:**
- **SICAR** (Sistema de Cadastro Ambiental Rural) — shapefiles do estado de Mato Grosso
- Saída: parquets GeoJSON-compatíveis em `processed/vectors/`

---

## Pré-requisitos

| Ferramenta | Versão mínima |
|---|---|
| Python | 3.11+ |
| GDAL / GEOS | instalado no sistema |

### Instalar GDAL no Windows
```powershell
# Opção 1 — OSGeo4W (recomendado)
# Baixar em: https://trac.osgeo.org/osgeo4w/

# Opção 2 — conda
conda install -c conda-forge gdal geopandas
```

---

## Instalação

```bash
git clone https://github.com/mrclimadev/car-doutor-pipeline.git
cd car-doutor-pipeline

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/Mac

pip install -r requirements.txt
```

---

## Estrutura de diretórios esperada

```
data-pipeline/
  raw/
    sicar_mt/
      AREA_IMOVEL.zip         ← baixar manualmente do SICAR (ver abaixo)
      APPS.zip
      VEGETACAO_NATIVA.zip
      HIDROGRAFIA.zip
      AREA_CONSOLIDADA.zip
      USO_RESTRITO.zip
  processed/
    vectors/
      sicar_area_imovel.parquet    ← gerado pelo convert_to_parquet.py
      sicar_apps.parquet
      sicar_hidrografia.parquet
      sicar_vegetacao_nativa.parquet
      sicar_area_consolidada.parquet
      sicar_uso_restrito.parquet
```

---

## Passo 1 — Baixar os dados do SICAR

Os dados não estão no repositório (arquivos grandes). Baixe manualmente:

1. Acesse https://www.car.gov.br/publico/municipios/downloads
2. Selecione o estado **Mato Grosso (MT)**
3. Baixe os shapefiles: `AREA_IMOVEL`, `APPS`, `VEGETACAO_NATIVA`, `HIDROGRAFIA`, `AREA_CONSOLIDADA`, `USO_RESTRITO`
4. Coloque os ZIPs em `raw/sicar_mt/`

Ou use o script de download (se disponível):
```bash
python download_bases.py
```

---

## Passo 2 — Converter para Parquet

```bash
python convert_to_parquet.py
```

Isso vai:
1. Extrair os ZIPs em `raw/sicar_mt/*_extracted/`
2. Ler os shapefiles com GeoPandas
3. Reprojetar para EPSG:4326
4. Salvar em `processed/vectors/*.parquet`

---

## Passo 3 — Publicar no S3 (opcional, produção)

Configure as credenciais AWS:
```bash
aws configure
# ou defina no .env:
#   AWS_ACCESS_KEY_ID=...
#   AWS_SECRET_ACCESS_KEY=...
```

Configure o `.env`:
```bash
copy .env.example .env
# Edite S3_BUCKET, S3_PREFIX, AWS_REGION
```

Faça o upload:
```bash
python upload_to_s3.py
```

Os parquets ficam disponíveis em:
```
s3://car-doutor-geodata/bases/mt/vectors/*.parquet
```

O backend lê diretamente do S3 com `DATA_SOURCE=s3`.

---

## Pipeline completo (Windows)

```powershell
.\run_pipeline.ps1
```

---

## DVC (rastreamento de versão dos dados)

O `dvc.yaml` define o pipeline completo para uso com DVC:

```bash
pip install dvc[s3]
dvc init

# Configurar remote S3
dvc remote add -d s3remote s3://car-doutor-geodata/dvc-store
dvc remote modify s3remote region us-east-1

# Executar pipeline completo
dvc repro

# Publicar dados no remote
dvc push

# Em outra máquina — baixar dados
dvc pull
```

---

## Arquivos gerados

| Arquivo | Conteúdo | Tamanho aprox. |
|---|---|---|
| `sicar_area_imovel.parquet` | Polígonos de todos os imóveis CAR | ~500 MB (MT) |
| `sicar_apps.parquet` | Áreas de Preservação Permanente declaradas | ~200 MB |
| `sicar_hidrografia.parquet` | Cursos d'água declarados | ~100 MB |
| `sicar_vegetacao_nativa.parquet` | Vegetação nativa remanescente | ~150 MB |
| `sicar_area_consolidada.parquet` | Áreas consolidadas | ~80 MB |
| `sicar_uso_restrito.parquet` | Áreas de uso restrito | ~50 MB |

---

## Repositórios relacionados

- **Backend:** https://github.com/mrclimadev/car-doutor-backend
- **Frontend:** https://github.com/mrclimadev/car-doutor-frontend
