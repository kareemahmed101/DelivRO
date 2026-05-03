import pandas as pd
from io import BytesIO

# Column layout after adding "Type" (B):
#   A=Order #  B=Type  C=Arrival  D=Prep Wait  E=Prep Time
#   F=Driver Wait  G=Travel Time  H=Total Time  I=Delayed  J=Status

def export_orders_excel(results):
    output = BytesIO()

    orders_df = pd.DataFrame(results.order_log)
    orders_df = orders_df.replace("—", "")
    orders_df = orders_df.fillna("")

    # Convert time columns to floats (incomplete rows become NaN)
    numeric_cols = ["Arrival", "Prep Wait", "Prep Time", "Driver Wait", "Travel Time", "Total Time"]
    for col in numeric_cols:
        orders_df[col] = pd.to_numeric(orders_df[col], errors="coerce")

    n = len(orders_df)

    with pd.ExcelWriter(output, engine="openpyxl") as writer:

        # ── Orders sheet ─────────────────────────────────────────────────────
        orders_df.to_excel(writer, sheet_name="Orders", index=False)
        ws = writer.sheets["Orders"]

        # Hide raw numeric time columns (C → H); keep A=Order#, B=Type visible
        for col_letter in ["C", "D", "E", "F", "G", "H"]:
            ws.column_dimensions[col_letter].hidden = True

        # Column I: Delayed  — formula references Total Time in H
        # Override the Python-written values with live Excel formulas
        for i in range(2, n + 2):
            ws[f"I{i}"] = f'=IF(H{i}="","—",IF(H{i}>45,"Yes","No"))'

        # Column K: Speed Category (J is Status, skip to K)
        ws["K1"] = "Speed Category"
        for i in range(2, n + 2):
            ws[f"K{i}"] = (
                f'=IF(H{i}="","",IF(H{i}<=30,"Fast",'
                f'IF(H{i}<=45,"Normal",IF(H{i}<=60,"Late","Very Late"))))'
            )

        # Columns M–R: hh:mm formatted versions of the time columns
        headers = [
            "Arrival (hh:mm)",
            "Prep Wait (hh:mm)",
            "Prep Time (hh:mm)",
            "Driver Wait (hh:mm)",
            "Travel Time (hh:mm)",
            "Total Time (hh:mm)",
        ]
        new_cols = ["M", "N", "O", "P", "Q", "R"]
        src_cols = ["C", "D", "E", "F", "G", "H"]   # ← now C–H, not B–G

        for col_letter, header in zip(new_cols, headers):
            ws[f"{col_letter}1"] = header

        for i in range(2, n + 2):
            for new_col, src_col in zip(new_cols, src_cols):
                ws[f"{new_col}{i}"] = f"={src_col}{i}/1440"
                ws[f"{new_col}{i}"].number_format = "hh:mm"

        # ── Summary sheet ─────────────────────────────────────────────────────
        summary_rows = [
            ["Total Orders",            "=COUNTA(Orders!A2:A1000)"],
            ["Completed Orders",        '=COUNTIF(Orders!J2:J1000,"Completed")'],
            ["Delayed Orders",          '=COUNTIF(Orders!I2:I1000,"Yes")'],
            ["Delay Rate (%)",          '=IFERROR(COUNTIF(Orders!I2:I1000,"Yes")/COUNTIF(Orders!J2:J1000,"Completed")*100,0)'],
            ["Avg Delivery Time (min)", '=IFERROR(AVERAGEIF(Orders!H2:H1000,">0"),0)'],
        ]
        summary_df = pd.DataFrame(summary_rows, columns=["Metric", "Value"])
        summary_df.to_excel(writer, sheet_name="Summary", index=False)

    output.seek(0)
    return output
