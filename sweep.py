"""Service-setting sweep. Reproduces the controlled comparison in Chapter 0:
buyer A and buyer C run across seven service settings, so the two can be
compared at equal inventory rather than at equal service.

    python sweep.py --plants 300 --out out_sweep
"""
import argparse, csv, os
import simulate as S

SETTINGS = [(90.0, 1.2816), (93.0, 1.4758), (95.0, 1.6449), (97.0, 1.8808),
            (98.0, 2.0537), (99.0, 2.3263), (99.5, 2.5758)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plants", type=int, default=300)
    ap.add_argument("--out", default="out_sweep")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for sl, z in SETTINGS:
        S.Z_SERVICE = z
        df = S.run(a.plants, "AC")
        df = df[df.rho < S.SATURATED_RHO]
        for pol in "AC":
            d = df[df.policy == pol]
            rows.append(dict(service_setting=sl, z=round(z, 4), policy=pol,
                             days_cover=round(float((d.avg_on_hand / d.d_mean).median()), 2),
                             pct_below_95=round(float(100 * (d.fill < 0.95).mean()), 2),
                             n=int(len(d))))
            print("  z=%.4f (%.1f%%) policy %s -> cover %5.1f d, below 95%%: %5.2f%%"
                  % (z, sl, pol, rows[-1]["days_cover"], rows[-1]["pct_below_95"]), flush=True)
    with open(os.path.join(a.out, "sweep.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("\n=== A vs C AT MATCHED INVENTORY ===", flush=True)
    A = sorted([r for r in rows if r["policy"] == "A"], key=lambda r: r["days_cover"])
    C = sorted([r for r in rows if r["policy"] == "C"], key=lambda r: r["days_cover"])
    for cv in (12, 14, 16, 18):
        def interp(series):
            for i in range(len(series) - 1):
                x0, x1 = series[i]["days_cover"], series[i+1]["days_cover"]
                if x0 <= cv <= x1 and x1 > x0:
                    t = (cv - x0) / (x1 - x0)
                    return series[i]["pct_below_95"] + t * (series[i+1]["pct_below_95"] - series[i]["pct_below_95"])
            return None
        pa, pc = interp(A), interp(C)
        if pa is None or pc is None:
            print("  %2d days cover : outside the swept range" % cv); continue
        print("  %2d days cover : A %5.2f%% below 95%%   C %5.2f%% below 95%%" % (cv, pa, pc), flush=True)

if __name__ == "__main__":
    main()
