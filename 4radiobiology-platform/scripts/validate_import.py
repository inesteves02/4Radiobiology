"""
Validação do import feito por bddDistance.py.

Compara o conteúdo da tabela studiedmodel (e tabelas pai) com o ficheiro Excel
de origem. Reporta:
  1. Contagens (nº de linhas inseridas vs nº de linhas no Excel)
  2. Integridade das foreign keys (ids órfãos)
  3. Correspondência linha-a-linha (a linha i da DB tem o endpoint/modelo/
     structure da linha i do Excel?)

Não escreve nada na base de dados — é só leitura.
"""
import os
import sys
import urllib.parse
import pandas as pd
from sqlalchemy import create_engine, text

# consola Windows (cp1252) não suporta alguns caracteres dos prints
sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --local (XAMPP, por omissão) ou --prod (FCUL, precisa da VPN) — ver db_config.py
from db_config import get_engine
engine = get_engine()  # só leitura, não precisa de confirmação

excel_doc = os.path.join(BASE_DIR, "data", "DB.xlsx")
df = pd.read_excel(excel_doc, sheet_name=0, skiprows=1, header=None)


def excel_col_to_index(col_letter):
    col_letter = col_letter.upper()
    idx = 0
    for c in col_letter:
        idx = idx * 26 + (ord(c) - ord('A') + 1)
    return idx - 1


col_nameStructure = excel_col_to_index('B')
col_nameEndpoint = excel_col_to_index('C')
col_nameModel = excel_col_to_index('BS')
col_quid = excel_col_to_index('BY')

problems = []

with engine.connect() as conn:
    # ----------------------------------------------------------------
    # 1. CONTAGENS
    # ----------------------------------------------------------------
    n_db = conn.execute(text("SELECT COUNT(*) FROM studiedmodel")).scalar()
    n_xl = len(df)
    print("=== 1. CONTAGENS ===")
    print(f"  Linhas no Excel       : {n_xl}")
    print(f"  Linhas em studiedmodel: {n_db}")
    if n_db != n_xl:
        problems.append(f"Contagem difere: Excel={n_xl}, DB={n_db}")
    else:
        print("  OK - contagens iguais")

    # ----------------------------------------------------------------
    # 2. INTEGRIDADE DAS FOREIGN KEYS (ids que nao existem no pai)
    # ----------------------------------------------------------------
    print("\n=== 2. FOREIGN KEYS ORFAS ===")
    fk_checks = {
        "idStructure -> structure":   "SELECT COUNT(*) FROM studiedmodel s LEFT JOIN structure p ON s.idStructure = p.idStructure WHERE s.idStructure IS NOT NULL AND p.idStructure IS NULL",
        "idEndpoint -> ref_endpoint": "SELECT COUNT(*) FROM studiedmodel s LEFT JOIN ref_endpoint p ON s.idEndpoint = p.idEndpoint WHERE s.idEndpoint IS NOT NULL AND p.idEndpoint IS NULL",
        "idRefModel -> ref_model":    "SELECT COUNT(*) FROM studiedmodel s LEFT JOIN ref_model p ON s.idRefModel = p.idRefModel WHERE s.idRefModel IS NOT NULL AND p.idRefModel IS NULL",
        "idReference -> reference_pub": "SELECT COUNT(*) FROM studiedmodel s LEFT JOIN reference_pub p ON s.idReference = p.idReference WHERE s.idReference IS NOT NULL AND p.idReference IS NULL",
    }
    for label, q in fk_checks.items():
        try:
            n_orphan = conn.execute(text(q)).scalar()
            status = "OK" if n_orphan == 0 else f"!!! {n_orphan} ORFAS"
            print(f"  {label:32s}: {status}")
            if n_orphan:
                problems.append(f"{n_orphan} fk orfas em {label}")
        except Exception as e:
            print(f"  {label:32s}: erro ao verificar ({e})")

    # ----------------------------------------------------------------
    # 3. CORRESPONDENCIA LINHA-A-LINHA COM O EXCEL
    #    Assume idStudiedModel == indice_da_linha + 1 (insercao em ordem)
    # ----------------------------------------------------------------
    print("\n=== 3. CORRESPONDENCIA LINHA-A-LINHA ===")
    rows = conn.execute(text("""
        SELECT s.idStudiedModel,
               re.nameEndpoint   AS db_endpoint,
               rm.nameModel      AS db_model,
               rs.nameStructure  AS db_structure
        FROM studiedmodel s
        LEFT JOIN ref_endpoint re ON s.idEndpoint   = re.idEndpoint
        LEFT JOIN ref_model    rm ON s.idRefModel   = rm.idRefModel
        LEFT JOIN structure    st ON s.idStructure  = st.idStructure
        LEFT JOIN ref_structure rs ON st.idRefStructure = rs.idRefStructure
        ORDER BY s.idStudiedModel
    """)).fetchall()
    db_by_id = {r[0]: r for r in rows}

    def norm(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        return str(v).strip()

    def same(a, b):
        # comparação insensível à casa: "Dry eye" == "Dry Eye"
        a, b = norm(a), norm(b)
        if a is None or b is None:
            return a == b
        return a.lower() == b.lower()

    n_mismatch = 0
    for i, xl in df.iterrows():
        sid = i + 1
        db = db_by_id.get(sid)
        if db is None:
            problems.append(f"Linha {sid}: sem registo na DB")
            n_mismatch += 1
            continue
        _, db_endpoint, db_model, db_structure = db
        for field, xl_val, db_val in [
            ("endpoint",  xl[col_nameEndpoint],  db_endpoint),
            ("model",     xl[col_nameModel],     db_model),
            ("structure", xl[col_nameStructure], db_structure),
        ]:
            if not same(xl_val, db_val):
                n_mismatch += 1
                if n_mismatch <= 20:  # nao floodar o ecra
                    print(f"  Linha {sid:3d} [{field}]: Excel={norm(xl_val)!r} != DB={norm(db_val)!r}")
                problems.append(f"Linha {sid} {field}: {norm(xl_val)!r} != {norm(db_val)!r}")
    if n_mismatch == 0:
        print("  OK - todas as linhas correspondem (endpoint, modelo, structure)")
    elif n_mismatch > 20:
        print(f"  ... e mais {n_mismatch - 20} divergencias")

# ----------------------------------------------------------------
# RESUMO
# ----------------------------------------------------------------
print("\n=== RESUMO ===")
if not problems:
    print("TUDO OK - nenhum problema encontrado.")
else:
    print(f"{len(problems)} problema(s) encontrado(s):")
    for p in problems[:50]:
        print(f"  - {p}")
