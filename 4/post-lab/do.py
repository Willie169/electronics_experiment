import re
import math
import csv
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# SI prefixes with their exponents
_SI_PREFIXES = {
    24: "Y",  # yotta
    21: "Z",  # zetta
    18: "E",  # exa
    15: "P",  # peta
    12: "T",  # tera
    9: "G",  # giga
    6: "M",  # mega
    3: "k",  # kilo
    0: "",  # (none)
    -3: "m",  # milli
    -6: "μ",  # micro (U+03BC)
    -9: "n",  # nano
    -12: "p",  # pico
    -15: "f",  # femto
    -18: "a",  # atto
    -21: "z",  # zepto
    -24: "y",  # yocto
}

_PREFIX_TO_EXP = {v: k for k, v in _SI_PREFIXES.items()}
_PREFIX_TO_EXP["µ"] = -6  # U+00B5


def to_si_string(value, sig_digits=3):
    """
    Convert a number to a string with an SI prefix given the number significant digits.
    """
    if sig_digits < 1:
        raise ValueError("sig_digits must be >= 1")
    v = float(value)
    if v == 0 or math.isnan(v) or math.isinf(v):
        return f"{v:.{sig_digits}g}"
    exp10 = math.floor(math.log10(abs(v)))
    si_exp = (exp10 // 3) * 3
    si_exp = max(min(si_exp, max(_SI_PREFIXES)), min(_SI_PREFIXES))
    prefix = _SI_PREFIXES[si_exp]
    scaled = v / (10.0**si_exp)
    formatted = f"{scaled:.{sig_digits}g}"
    return f"{formatted} {prefix}".strip()


_SI_PARSE_RE = re.compile(
    r"^\s*"
    r"(?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"
    r"\s*"
    r"(?P<prefix>[a-zA-Zμµ]?)"  # μ (U+03BC), µ (U+00B5)
    r"\s*$"
)


def parse_si_string(text):
    if isinstance(text, (int, float, np.number)):
        return float(text)
    if not isinstance(text, str):
        raise TypeError("Input must be a string")
    m = _SI_PARSE_RE.match(text)
    if not m:
        raise ValueError(f"Cannot parse SI string: {text!r}")
    num_str = m.group("num")
    prefix = m.group("prefix")
    value = float(num_str)
    if prefix:
        if prefix not in _PREFIX_TO_EXP:
            raise ValueError(f"Unknown SI prefix: {prefix!r}")
        value *= 10.0 ** _PREFIX_TO_EXP[prefix]
    return value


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
    """
    Analyze gain, cutoff frequencies, bandwidth, and GBW.
    Returns a dict of metrics.
    """
    gain_db = 20 * np.log10(np.abs(gain))
    peak_gain_db, f_L, f_H = find_cutoff_frequencies(freq, gain_db)
    peak_gain = 10 ** (peak_gain_db / 20)
    cutoff_gain_db = peak_gain_db - 3.0
    cutoff_gain = 10 ** (cutoff_gain_db / 20)
    if f_L is not None and f_H is not None:
        bandwidth = f_H - f_L
        gbw = peak_gain * bandwidth
    else:
        bandwidth = None
        gbw = None
    return {
        "Peak gain": peak_gain,
        "Peak gain (dB)": peak_gain_db,
        "Cutoff gain": cutoff_gain,
        "Cutoff gain (dB)": cutoff_gain_db,
        "f_L": f_L,
        "f_H": f_H,
        "Bandwidth": bandwidth,
        "Gain-bandwidth product": gbw,
    }


_METRIC_ROWS = [
    ("Peak gain", "", True),
    ("Peak gain (dB)", "", False),
    ("Cutoff gain", "", True),
    ("Cutoff gain (dB)", "", False),
    ("f_L", "(Hz)", True),
    ("f_H", "(Hz)", True),
    ("Bandwidth", "(Hz)", True),
    ("Gain-bandwidth product", "(Hz)", True),
]


def write_metrics_csv(filename, results, sig_digits=3):
    columns = list(results.keys())

    def _fmt(value, use_si):
        if value is None:
            return "N/A"
        if use_si:
            return to_si_string(value)
        return f"{value:g}"

    with open(filename, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([""] + columns)
        for display, unit, use_si in _METRIC_ROWS:
            row = [f"{display} {unit}" if unit else display]
            for col in columns:
                value = results[col].get(display)
                row.append(_fmt(value, use_si))
            writer.writerow(row)


def main(input_file, vsig, output_file, plot_file):
    df = pd.read_csv(input_file)
    required_columns = ["f", "|v_{opp}| with C_S", "|v_{opp}| without C_S"]
    for col in required_columns:
        if col not in df.columns:
            raise ValueError(f"Missing CSV column: {col}")
    if vsig <= 0:
        raise ValueError("vsig must be positive.")
    for col in required_columns:
        df[col] = df[col].apply(parse_si_string)
    if df[required_columns].isna().any().any():
        raise ValueError("Input CSV contains missing or invalid data.")
    df = df.sort_values("f").reset_index(drop=True)
    freq = df["f"].to_numpy()
    if np.any(freq <= 0):
        raise ValueError("All frequencies must be positive.")
    gain_cs = df["|v_{opp}| with C_S"].to_numpy() / (2 * vsig)
    gain_no_cs = df["|v_{opp}| without C_S"].to_numpy() / (2 * vsig)
    gain_cs_db = 20 * np.log10(np.abs(gain_cs))
    gain_no_cs_db = 20 * np.log10(np.abs(gain_no_cs))
    result = pd.DataFrame(
        {
            "Frequency (Hz)": freq,
            "|v_o/v_{sig}| with C_S": gain_cs,
            "|v_o/v_{sig}| without C_S": gain_no_cs,
            "|v_o/v_{sig}| with C_S (dB)": gain_cs_db,
            "|v_o/v_{sig}| without C_S (dB)": gain_no_cs_db,
        }
    )
    num_cols = result.select_dtypes(include="number").columns
    result[num_cols] = result[num_cols].map(lambda x: to_si_string(x))
    result.to_csv(output_file, index=False, float_format=to_si_string)
    cs = analyze_configuration(freq, gain_cs, "With C_S")
    no_cs = analyze_configuration(freq, gain_no_cs, "Without C_S")
    write_metrics_csv(
        "metrics.csv",
        {"With Cs": cs, "Without Cs": no_cs},
    )
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.semilogx(freq, gain_cs_db, "o-", label="With $C_s$")
    ax.semilogx(freq, gain_no_cs_db, "s-", label="Without $C_s$")

    def annotate_cutoffs(data, label, color):
        ax.axhline(
            data["Peak gain (dB)"],
            color=color,
            linestyle="--",
            alpha=0.5,
            label=f"{label} peak = {to_si_string(data["Peak gain (dB)"])} dB",
        )
        ax.axhline(
            data["Cutoff gain (dB)"],
            color=color,
            linestyle="--",
            alpha=0.5,
            label=f"{label} -3 dB = {to_si_string(data["Cutoff gain (dB)"])} dB",
        )
        for name, f in [("$f_L$", data["f_L"]), ("$f_H$", data["f_H"])]:
            if f is not None:
                ax.axvline(
                    f,
                    color=color,
                    linestyle=":",
                    alpha=0.7,
                    label=f"{label} {name} = {to_si_string(f)} Hz",
                )

    annotate_cutoffs(cs, "With $C_s$", color="C0")
    annotate_cutoffs(no_cs, "Without $C_s$", color="C1")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Voltage Gain (dB)")
    ax.set_title("Bode Magnitude Plot")
    ax.grid(True, which="both", linestyle="--", alpha=0.5)
    ax.legend(fontsize=10, loc=2)
    fig.tight_layout()
    fig.savefig(plot_file, dpi=300)


if __name__ == "__main__":
    main(
        input_file="data.csv",
        vsig=0.2,
        output_file="processed_data.csv",
        plot_file="bode_plot.png",
    )
