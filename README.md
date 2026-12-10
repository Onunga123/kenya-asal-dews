# Kenya ASAL Drought Early Warning and Decision Support System (DEWS)

**AI-assisted drought monitoring, forecasting and decision support for Kenya's Arid and Semi-Arid Lands (ASALs).**

The Kenya ASAL Drought Early Warning and Decision Support System (DEWS) is a data-driven initiative designed to strengthen drought monitoring, early warning and evidence-based decision-making across six ASAL counties: **Turkana, Marsabit, Wajir, Mandera, Garissa and Isiolo**.

The system integrates satellite-derived climate observations, food-security information, geospatial datasets and machine-learning techniques to support the identification, monitoring and assessment of drought risk. Its intended users include drought-management institutions, county coordinators and other stakeholders involved in climate resilience and humanitarian planning.

## Objectives

- Improve access to consolidated, geographically relevant drought information.
- Support the monitoring of historical and emerging drought conditions.
- Generate experimental, data-driven drought forecasts.
- Integrate climate-related hazard indicators with food-security and vulnerability information.
- Provide accessible visualisations and decision-support outputs for planning and response.

## Core capabilities

The system is designed to provide the following capabilities:

- **Climate monitoring:** Analysis of precipitation and climate variables using CHIRPS and ERA5 datasets.
- **Drought indicators:** Calculation of Standardized Precipitation Index indicators, including SPI-3 and SPI-6.
- **Drought forecasting:** Random Forest classification models for experimental 1-, 2- and 3-month drought forecasts.
- **Food-security monitoring:** Integration of official Integrated Food Security Phase Classification (IPC) information through the IPC-CH API.
- **Drought Risk Index:** A composite assessment incorporating drought hazard, food-security conditions and vulnerability indicators.
- **Geospatial analysis:** Interactive county-level visualisation of drought conditions and risk.
- **Decision support:** Dashboards, data-driven advisories, alerts and downloadable analytical outputs.

## Geographic scope

The initial implementation focuses on six counties in Kenya's ASAL region:

| County | Country |
|---|---|
| Turkana | Kenya |
| Marsabit | Kenya |
| Wajir | Kenya |
| Mandera | Kenya |
| Garissa | Kenya |
| Isiolo | Kenya |

The primary analytical resolution is county-level. Sub-county analysis will only be provided where the underlying datasets support that level of geographic detail.

## Data sources

The system draws on established climate, food-security and geospatial data sources.

| Data source | Application |
|---|---|
| CHIRPS — Climate Hazards Center | Historical and ongoing precipitation analysis |
| ERA5 — Copernicus Climate Change Service | Historical climate variables and derived indicators |
| IPC-CH API | Official food-security classifications and population estimates |
| Humanitarian Data Exchange (HDX) | Supplementary humanitarian and geospatial datasets |
| GADM | Administrative boundary data |

Data coverage, resolution, licensing and limitations are assessed before datasets are incorporated into analytical outputs.

## Technology stack

The project uses an open-source, Python-based technology stack.

| Component | Technology |
|---|---|
| Programming language | Python 3.12 |
| Application framework | Streamlit |
| Data analysis | pandas, NumPy, xarray |
| Geospatial processing | GeoPandas |
| Machine learning | scikit-learn |
| Data visualisation | Altair, pydeck / Folium |
| Data storage | Parquet, SQLite |
| Testing | pytest |
| Version control | Git and GitHub |

## Scientific integrity and responsible use

The system is intended to support, not replace, professional drought assessment and decision-making.

The following principles guide its development and use:

- Model-generated forecasts are identified as experimental until adequately validated.
- IPC food-security classifications are treated as food-security outcomes, not direct measurements of meteorological drought.
- Observations, derived indicators, proxies and predictions are clearly distinguished.
- Geographic outputs do not imply a level of detail beyond the resolution of the underlying data.
- Data gaps, uncertainty, methodological assumptions and known limitations are disclosed.
- Missing observations are not fabricated or presented as verified measurements.

## Security and data management

Credentials and sensitive configuration values are managed through environment variables and deployment secrets. API keys are not embedded in application code, exposed in the user interface or committed to version control.

Raw datasets, processed analytical outputs and model artifacts are managed separately from source code, with appropriate provenance and reproducibility practices.

## Project status

**Status: Under development.**

The initial development focuses on establishing reliable data pipelines, implementing drought indicators and forecasting workflows, and delivering a functional decision-support prototype. Forecast validation, data coverage and operational suitability will be assessed as the system develops.

## Installation and usage

Installation and usage instructions will be provided as the application reaches its first runnable release.

**Prerequisites:** Python 3.12, Git and the required external data access credentials.

## License

The project license will be specified before public distribution.