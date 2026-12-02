from pathlib import Path
from dotenv import load_dotenv
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parent

# Charge .env
load_dotenv(PROJECT_ROOT / ".env")

# Exemple :
# python run_dbt.py debug
# python run_dbt.py run
# python run_dbt.py test
# python run_dbt.py build
# python run_dbt.py run --select 02_silver
# python run_dbt.py run --select dim_fdi_restaurants

dbt_args = sys.argv[1:]

subprocess.run(
    [
        "dbt",
        *dbt_args,
        "--profiles-dir",
        str(PROJECT_ROOT / ".dbt"),
    ],
    cwd=PROJECT_ROOT / "FoodIsland_DBT" / "foodisland_project",
    check=True,
)