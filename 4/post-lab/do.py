import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

PREFIXES = {
    "M": 1e6,
    "k": 1e3,
    "m": 1e-3,
}


def parse_prefix(value):
    if pd.isna(value):
        return np.nan
    if isinstance(value, (int, float, np.number)):
        return float(value)
    value = str(value).strip()
    match = re.fullmatch(
        r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([Mkm]?)", value
    )
    if not match:
        raise ValueError(f"Invalid SI value: {value!r}")
    number, prefix = match.groups()
    return float(number) * PREFIXES.get(prefix, 1.0)


def find_cutoff_frequencies(freq, gain_db):
    """
    Find lower and upper -3 dB cutoff frequencies.
    Uses maximum measured gain as the reference.
    Interpolates linearly in log-frequency.
    """
    peak_idx = np.argmax(gain_db)
    peak_gain_db = gain_db[peak_idx]
    cutoff_db = peak_gain_db - 3.0
    f_L = None
    f_H = None
    for i in range(peak_idx - 1, -1, -1):
        if gain_db[i] <= cutoff_db <= gain_db[i + 1]:
            log_f = np.interp(
                cutoff_db,
                [gain_db[i], gain_db[i + 1]],
                [np.log10(freq[i]), np.log10(freq[i + 1])],
            )
            f_L = 10**log_f
            break
    for i in range(peak_idx, len(freq) - 1):
        if gain_db[i] >= cutoff_db >= gain_db[i + 1]:
            log_f = np.interp(
                cutoff_db,
                [gain_db[i], gain_db[i + 1]],
                [np.log10(freq[i]), np.log10(freq[i + 1])],
            )
            f_H = 10**log_f
            break
    return peak_gain_db, f_L, f_H


def analyze_configuration(freq, gain, label):
    """Analyze gain, cutoff frequencies, bandwidth, and GBW."""
    gain_db = 20 * np.log10(np.abs(gain))
    peak_gain_db, f_L, f_H = find_cutoff_frequencies(freq, gain_db)
    peak_gain = 10 ** (peak_gain_db / 20)
    cutoff_gain = peak_gain / np.sqrt(10)
    print(f"\n{label}")
    print("-" * 45)
    print(f"Peak gain:   {peak_gain:.4g}")
    print(f"Cutoff gain: {cutoff_gain:.4g}")
    if f_L is not None:
        print(f"f_L:         {f_L:.4g} Hz")
    else:
        print("f_L:         Not found")
    if f_H is not None:
        print(f"f_H:         {f_H:.4g} Hz")
    else:
        print("f_H:         Not found")
    if f_L is not None and f_H is not None:
        bandwidth = f_H - f_L
        gbw = peak_gain * bandwidth
        print(f"BW:          {bandwidth:.4g} Hz")
        print(f"GBW:         {gbw:.4g} Hz")
    else:
        bandwidth = None
        gbw = None
        print("BW:          Not available")
        print("GBW:         Not available")
    return peak_gain_db, peak_gain, cutoff_gain, f_L, f_H, bandwidth, gbw


def main(input_file, vsig, output_file, plot_file):
    df = pd.read_csv(input_file)
    required_columns = ["f", "v_opp with Cs", "v_opp without Cs"]
    for col in required_columns:
        if col not in df.columns:
            raise ValueError(f"Missing CSV column: {col}")
    if vsig <= 0:
        raise ValueError("vsig must be positive.")
    for col in required_columns:
        df[col] = df[col].apply(parse_prefix)
    if df[required_columns].isna().any().any():
        raise ValueError("Input CSV contains missing or invalid data.")
    df = df.sort_values("f").reset_index(drop=True)
    freq = df["f"].to_numpy()
    if np.any(freq <= 0):
        raise ValueError("All frequencies must be positive.")
    gain_cs = df["v_opp with Cs"].to_numpy() / (2 * vsig)
    gain_no_cs = df["v_opp without Cs"].to_numpy() / (2 * vsig)
    gain_cs_db = 20 * np.log10(np.abs(gain_cs))
    gain_no_cs_db = 20 * np.log10(np.abs(gain_no_cs))
    result = pd.DataFrame(
        {
            "f": freq,
            "v_o/v_sig with Cs": gain_cs,
            "v_o/v_sig without Cs": gain_no_cs,
            "v_o/v_sig with Cs in dB": gain_cs_db,
            "v_o/v_sig without Cs in dB": gain_no_cs_db,
        }
    )
    result.to_csv(output_file, index=False)
    cs = analyze_configuration(freq, gain_cs, "With Cs")
    no_cs = analyze_configuration(freq, gain_no_cs, "Without Cs")
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.semilogx(freq, gain_cs_db, "o-", label="With $C_s$")
    ax.semilogx(freq, gain_no_cs_db, "s-", label="Without $C_s$")

    def annotate_cutoffs(data, label):
        peak_db, peak, cutoff, f_L, f_H, bw, gbw = data
        cutoff_db = peak_db - 3
        ax.axhline(cutoff_db, linestyle="--", alpha=0.5)
        for name, f in [("$f_L$", f_L), ("$f_H$", f_H)]:
            if f is not None:
                ax.axvline(f, linestyle=":", alpha=0.7)

                ax.annotate(
                    f"{label} {name} = {f:.3g} Hz",
                    xy=(f, cutoff_db),
                    xytext=(8, 10 if name == "$f_L$" else -20),
                    textcoords="offset points",
                    fontsize=8,
                )

    annotate_cutoffs(cs, "With $C_s$")
    annotate_cutoffs(no_cs, "Without $C_s$")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Voltage Gain (dB)")
    ax.set_title("Bode Magnitude Plot")
    ax.grid(True, which="both", linestyle="--", alpha=0.5)
    ax.legend()
    fig.tight_layout()
    fig.savefig(plot_file, dpi=300)


if __name__ == "__main__":
    main(
        input_file="data.csv",
        vsig=0.2,
        output_file="processed_data.csv",
        plot_file="bode_plot.png",
    )
