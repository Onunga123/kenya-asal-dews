# Kenya ASAL Drought Early Warning and Decision Support System

An integrated drought monitoring, forecasting, risk assessment, and decision-support platform for Kenya's six Arid and Semi-Arid Lands (ASAL) counties.

## Overview

The Kenya ASAL Drought Early Warning and Decision Support System (DEWS) provides a unified analytical environment for understanding drought conditions and their potential impacts across Turkana, Marsabit, Wajir, Mandera, Garissa, and Isiolo.

The application combines rainfall analysis, drought indicators, food-security information, population vulnerability, machine-learning forecasts, and geospatial visualisation to support county-level drought assessment and decision-making.

It transforms available climate and contextual datasets into analytical indicators, forecast outputs, composite drought-risk assessments, and decision-support information through an interactive Streamlit dashboard.

The system brings together five principal capabilities:

- Drought monitoring and climate analysis.
- Experimental multi-horizon drought forecasting.
- Food-security and population-vulnerability assessment.
- Composite Drought Risk Index computation.
- Interactive geospatial visualisation and decision support.

## Key Features

### Drought Monitoring

The system derives and analyses Standardised Precipitation Index (SPI) indicators at three accumulation periods:

- **SPI-1:** Short-term rainfall conditions.
- **SPI-3:** Seasonal rainfall conditions.
- **SPI-6:** Longer-term rainfall conditions.

These indicators provide complementary perspectives on rainfall deficits and drought conditions across the six counties.

### Multi-Horizon Drought Forecasting

Random Forest classification models generate experimental drought forecasts across three prediction horizons:

| Forecast | Prediction horizon |
|---|---|
| H1 | One month ahead |
| H2 | Two months ahead |
| H3 | Three months ahead |

The forecasting workflow incorporates engineered climate and contextual features, model training, temporal evaluation, and persisted model outputs.

Forecasts provide analytical indications of potential future drought conditions. They should not be interpreted as independently validated operational predictions.

### Drought Risk Assessment

The Drought Risk Index (DRI) integrates three dimensions of drought-related risk:

- **Hazard:** Drought conditions derived from climate indicators.
- **Food security:** Available food-security assessment information, including IPC classifications.
- **Vulnerability:** Population and other available contextual vulnerability information.

The resulting composite assessment supports examination of overall drought risk and the contribution of its underlying components.

### Food-Security Assessment

The application incorporates available Integrated Food Security Phase Classification (IPC) information through the IPC-CH API.

It presents available county-level food-security information and its contribution to drought-risk assessment while respecting the actual coverage periods of the underlying assessments.

### Geospatial Visualisation

Interactive county-level maps display the geographic distribution of drought risk and support comparisons across the six ASAL counties.

### Decision Support

The application translates analytical results into accessible decision-support information, including:

- Counties requiring attention.
- Current and forecast drought-risk conditions.
- Persistent risk across forecast periods.
- Signals contributing to elevated risk.
- County-level comparisons.
- Downloadable analytical outputs.

## Application Interface

The dashboard is organised into six primary pages.

| Page | Description |
|---|---|
| **Overview** | Presents the national drought situation, county risk indicators, forecast outlook, and key risk signals. |
| **County Monitor** | Provides detailed county-level monitoring, historical trends, risk components, forecasts, and advisories. |
| **Forecasts** | Compares drought forecasts and projected risk across counties and prediction horizons. |
| **Risk Map** | Displays interactive geographic visualisation of county-level drought risk. |
| **Food Security** | Presents available food-security assessments, vulnerability information, and their relationship to overall risk. |
| **Decision Support** | Highlights priority counties, persistent forecast risk, and the analytical signals supporting decision rules. |

## Technology Stack

| Component | Technology |
|---|---|
| Programming language | Python 3.12 |
| Dashboard framework | Streamlit |
| Data manipulation | Pandas, NumPy |
| Multidimensional data processing | Xarray |
| Geospatial analysis | GeoPandas, Rasterio, Rasterstats |
| Machine learning | Scikit-learn |
| Model persistence | Joblib |
| Analytical database | DuckDB |
| Analytical storage | Parquet |
| Charts and maps | Plotly |
| HTTP requests | Requests |
| Environment configuration | python-dotenv |
| Automated testing | Pytest |

The architecture separates data ingestion, analytical processing, forecasting, risk computation, and presentation. DuckDB and Parquet provide the analytical storage foundation.

## Repository Structure

```text
kenya-asal-dews/
│
├── components/          # Reusable dashboard components
│
├── config/              # Application configuration and data mappings
│
├── data/                # Data directories and local datasets
│
├── docs/                # Technical documentation and project records
│
├── pages/               # Streamlit dashboard pages
│   ├── 01_Overview.py
│   ├── 02_County.py
│   ├── 03_Forecast.py
│   ├── 05_FoodSecurity.py
│   ├── 08_Map.py
│   └── 09_Alerts.py
│
├── scripts/             # Pipeline and application execution scripts
│   ├── run_pipeline.ps1
│   ├── run_phase3_synthetic.ps1
│   ├── run_phase4_multihorizon.ps1
│   ├── run_phase5_dri.ps1
│   └── run_phase6.ps1
│
├── src/                 # Application and analytical source code
│   ├── ingestion/
│   ├── phase3/
│   ├── phase4/
│   └── phase5/
│
├── tests/               # Automated test suite
│
├── .env.example         # Example environment configuration
├── .gitignore
├── app.py               # Streamlit application entry point
├── pytest.ini           # Pytest configuration
├── requirements.txt     # Python dependencies
└── README.md
```

## Installation

### Prerequisites

- Python 3.12
- Git
- PowerShell 7 for executing the supplied pipeline scripts on Windows, macOS, or Linux.
- Internet access for external data acquisition where required.
- Required data inputs and configuration for the processing operations being executed.

### 1. Clone the repository

```bash
git clone https://github.com/Onunga123/kenya-asal-dews.git
cd kenya-asal-dews
```

### 2. Create a virtual environment

**Windows:**

```powershell
py -3.12 -m venv .venv
```

**macOS and Linux:**

```bash
python3.12 -m venv .venv
```

### 3. Activate the virtual environment

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS and Linux:**

```bash
source .venv/bin/activate
```

### 4. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 5. Configure the application

Create a local environment file from the supplied example.

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**macOS and Linux:**

```bash
cp .env.example .env
```

Configure the required values for the integrations and data sources you intend to use.

Keep credentials, API keys, and other sensitive configuration values in the local environment file. Do not commit them to version control.

## Running the Application

The application can be launched from the repository root after the required analytical outputs are available.

```bash
python -m streamlit run app.py
```

Alternatively, use the supplied Phase 6 runner:

```powershell
.\scripts\run_phase6.ps1
```

### Data and analytical processing

The repository includes dedicated execution scripts for its data and analytical processing components:

| Script | Function |
|---|---|
| `scripts/run_pipeline.ps1` | Executes the data-ingestion, source-validation, and Phase 2 data-preparation workflow. |
| `scripts/run_phase3_synthetic.ps1` | Generates the analytical foundation, drought indicators, and model features using the reproducible synthetic-data pathway. |
| `scripts/run_phase4_multihorizon.ps1` | Trains and evaluates the multi-horizon forecasting models. |
| `scripts/run_phase5_dri.ps1` | Generates the composite Drought Risk Index. |
| `scripts/run_phase6.ps1` | Launches the Streamlit application. |

These scripts support the reproducible execution of the analytical pipeline. Each processing component consumes the data and outputs required for its operation. The dashboard presents the resulting analytical products.

On macOS and Linux, PowerShell 7 can execute the supplied `.ps1` scripts using `pwsh`, for example:

```bash
pwsh ./scripts/run_pipeline.ps1
```

The application itself runs through Python and Streamlit and does not require PowerShell.

## Data Sources and Provenance

The system integrates available datasets from climate, food-security, administrative-boundary, population, and supplementary contextual sources.

| Dataset or source | Application |
|---|---|
| Synthetic rainfall data | Reproducible rainfall input for drought-indicator computation and analytical demonstration. |
| IPC-CH API | Food-security assessment classifications and related information. |
| geoBoundaries | Administrative boundaries supporting county-level spatial analysis. |
| WorldPop | Population information supporting vulnerability assessment. |
| NDMA bulletins | Supplementary drought-monitoring information. |
| WPdx | Supplementary water-point information where applicable. |
| ERA5 | Intended climate-data integration; currently represented by an implementation stub. |

### Data quality and interpretation

The system distinguishes between observed source information, supplementary data, and synthetic demonstration inputs.

The current reproducible rainfall pathway uses synthetic data rather than observed CHIRPS rainfall. Synthetic rainfall provides a consistent input for demonstrating and reproducing the analytical workflow, but it must not be interpreted as actual recorded rainfall.

The IPC-CH integration uses available assessment periods. IPC classifications are not assumed to represent continuous monthly observations.

NDMA inputs include collected real bulletins alongside synthetic demonstration data. Real bulletin coverage and extraction remain incomplete.

ERA5 ingestion is not currently active; its integration remains a stub.

These provenance distinctions are important when interpreting drought indicators, model forecasts, composite risk assessments, and dashboard outputs.

## Testing

The project includes automated tests using Pytest.

Run the complete test suite:

```bash
python -m pytest
```

Run tests with concise output:

```bash
python -m pytest -q
```

Check dependency consistency:

```bash
python -m pip check
```

## Documentation

Additional technical documentation, implementation specifications, phase records, data decisions, and operational instructions are maintained in the `docs/` directory.

These documents provide further detail on the system's analytical methods, data preparation, model development, risk computation, and implementation decisions.

## Limitations

The system is a functioning analytical prototype. Its outputs should be interpreted in the context of the following limitations:

- The current reproducible rainfall pathway uses synthetic data, not observed CHIRPS measurements.
- ERA5 ingestion is not yet implemented as an active data pipeline.
- IPC information is constrained by the availability and periods of published assessments.
- Real NDMA bulletin coverage and extraction are incomplete; synthetic demonstration inputs are also used.
- Forecast models are experimental and have not been independently validated for operational early-warning deployment.
- Composite risk results depend on the quality, availability, temporal alignment, and assumptions of their underlying datasets.

The application supports drought analysis and decision-making but does not replace official drought assessments, field verification, or institutional early-warning and response processes.

## License

No license is currently specified in the repository. Reuse, modification, and redistribution should therefore not be assumed to be permitted without an explicit license.
