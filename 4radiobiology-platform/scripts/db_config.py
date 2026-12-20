"""
Ligação à base de dados, partilhada por bddDistance.py e validate_import.py.

Uso:
    python scripts/bddDistance.py            → local (XAMPP), por omissão
    python scripts/bddDistance.py --local    → local (XAMPP), explícito
    python scripts/bddDistance.py --prod     → produção FCUL (precisa da VPN)

Scripts destrutivos (que apagam/reescrevem dados) chamam
get_engine(destructive=True): com --prod é pedida uma confirmação escrita
antes de tocar na produção.
"""
import argparse
import urllib.parse

from sqlalchemy import create_engine

LOCAL = dict(
    user="root",
    password="root",
    host="127.0.0.1",
    port=3306,
    database="db_4radbl",
)

# Production connection, also used by dump_schema.py (needs the FCUL VPN).
# FILL IN host, user and password (ask the site owner). Never commit the
# filled-in values: this repository is public. See README -> Configuration.
PROD = dict(
    user="",        # production database user
    password="",    # production database password
    host="",        # production database host
    port=3306,
    database="db_4radbl",
)


def get_engine(destructive=False):
    parser = argparse.ArgumentParser(add_help=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--prod", action="store_true",
                       help="ligar à produção da FCUL (precisa da VPN)")
    group.add_argument("--local", action="store_true",
                       help="ligar ao XAMPP local (por omissão)")
    args, _ = parser.parse_known_args()

    cfg = PROD if args.prod else LOCAL
    if args.prod and not (cfg["host"] and cfg["user"] and cfg["password"]):
        raise SystemExit(
            "Production connection not configured: fill in host, user and "
            "password in PROD in scripts/db_config.py (see README -> Configuration)."
        )
    label = "PRODUÇÃO" if args.prod else "local"
    print(f"Base de dados alvo: {label}  ({cfg['host']}/{cfg['database']})")

    if args.prod and destructive:
        answer = input(
            "AVISO: este script APAGA e reescreve dados na PRODUCAO.\n"
            "Escrever 'prod' para continuar: "
        )
        if answer.strip().lower() != "prod":
            raise SystemExit("Cancelado - nada foi alterado.")

    pw = urllib.parse.quote_plus(cfg["password"])
    return create_engine(
        f"mysql+pymysql://{cfg['user']}:{pw}@{cfg['host']}:{cfg['port']}/{cfg['database']}"
    )
