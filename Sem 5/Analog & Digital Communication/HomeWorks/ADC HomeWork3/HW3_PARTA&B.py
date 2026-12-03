"""
EE322 - HW03 Computing part (Part A and Part B)
Part A: unipolar/polar NRZ and RZ line codes, time domain and PSD
Part B: AWGN channel, matched filter, ML detection, BER vs Eb/N0, eye diagrams, A vs 2A
Needs: numpy, scipy, matplotlib
"""

import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import welch
from scipy.special import erfc

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
bit_period = 1.0                 # Tb = 1 s, so frequency is in units of 1/Tb
amplitude_A = 1.0            
samples_per_bit = 20             # time resolution (must be even so RZ can split the bit in half)
random_generator = np.random.default_rng(seed=322)

line_codes = ["Unipolar NRZ", "Unipolar RZ", "Polar NRZ", "Polar RZ"]


# ----------------------------------------------------------------------------
# Functions
# ----------------------------------------------------------------------------

##############################################################################
#make_one_pulse(code_name, amplitude)
#This will create the fundamental building block ofsignal: a single pulse representing a binary 1. It creates an array of 20 samples.
#For NonReturn to zero codes, the amplitude stays high for the entire bit.
#For Return to zero codes, it keeps the amplitudehigh for the first half of the bit, and forces the second half to zero

def make_one_pulse(code_name, amplitude):
    """Pulse that represents a binary '1'. NRZ: full bit. RZ: first half of the bit only."""
    pulse = np.full(samples_per_bit, amplitude, dtype=float)
    if not code_name.endswith("NRZ"):          # As RZ codes go back to zero in the 2nd half
        pulse[samples_per_bit // 2:] = 0.0
    return pulse

#######################################################################################
# build_waveform_per_bit(bits, code_name, amplitude)
# This takes an array of bits (like [1, 0, 1]) and turns them into their corresponding pulses, keeping them in aneat grid.
# If the code is Unipolar, a 1 gets the pulse, and a 0 gets nothing.
# If the code is Polar, a 1 gets a positive pulse and a 0gets a negative pulse.

def build_waveform_per_bit(bits, code_name, amplitude):
    """One row per bit, one column per time sample.
    Unipolar: 1 -> pulse, 0 -> nothing.   Polar: 1 -> +pulse, 0 -> -pulse."""
    pulse = make_one_pulse(code_name, amplitude)
    levels = 2 * bits - 1 if code_name.startswith("Polar") else bits
    return levels[:, None] * pulse[None, :]

##########################################################################################
# build_waveform(bits, code_name, amplitude)
# This uses the previous function but flattens the neat grid into one long, continuous signal
# This is actually transmitted over a wire or through air

def build_waveform(bits, code_name, amplitude):
    """Same thing but as one long continuous signal."""
    return build_waveform_per_bit(bits, code_name, amplitude).ravel()
#####################################################################################

#energy_per_bit(code_name, amplitude)
#This calculates the average energy (Eb) required to send one bit. 
#It finds the physical energy of a 1 pulse. 
# If you are using a polar code, a 0 uses the exact same amount of energy as a 1. 
# If you are using a unipolar code, a 0 uses zero energy. 
# It averages the two scenarios.

def energy_per_bit(code_name, amplitude):
    """Eb for equally likely bits. Unipolar: a '0' costs nothing. Polar: a '0' costs the same as a '1'."""
    time_step = bit_period / samples_per_bit
    energy_of_one = np.sum(make_one_pulse(code_name, amplitude) ** 2) * time_step
    energy_of_zero = energy_of_one if code_name.startswith("Polar") else 0.0
    return (energy_of_one + energy_of_zero) / 2

###########################################################################################

#standard math function used in digital communications to calculate probabilities in a Gaussian (normal) distribution.
def q_function(x):
    """Gaussian tail probability Q(x)."""
    return 0.5 * erfc(x / np.sqrt(2))

###########################################################################################

#theoretical_ber(code_name, amplitude, noise_N0)
#This calculates the exact mathematical expectation for our Bit Error Rate (BER). 
# It looks at the energy difference (distance) between a 1 and a 0 
# for our specific line code, compares it to the noise level (noise_N0), 
# and uses the q_function to predict how often errors should happen.

def theoretical_ber(code_name, amplitude, noise_N0):
    """Pb = Q( sqrt( d^2 / (2 N0) ) ), d^2 = energy of (s1(t) - s0(t))."""
    time_step = bit_period / samples_per_bit
    energy_of_one = np.sum(make_one_pulse(code_name, amplitude) ** 2) * time_step
    distance_squared = 4 * energy_of_one if code_name.startswith("Polar") else energy_of_one
    return q_function(np.sqrt(distance_squared / (2 * noise_N0)))

#############################################################################################

#This is the core simulation of the communication system:
#It generates a random sequence of bits and builds the long waveform.
#It will add random Gaussian noise to simulate a real world channel.
#It passes the noisy signal through a "matched filter" by correlating each bit period with the ideal pulse shape. This smooths out the noise and maximizes the signal strength.
#It compares the output to a threshold to guess what bit was sent.

def simulate_ber(code_name, amplitude, noise_N0, number_of_bits):
    """Random bits -> line code -> AWGN -> matched filter -> ML decision -> count errors."""
    time_step = bit_period / samples_per_bit
    noise_std = np.sqrt(noise_N0 / (2 * time_step))          # sampled white noise, PSD N0/2
    pulse = make_one_pulse(code_name, amplitude)

    # matched filter output (without noise) for a 1 and for a 0
    output_for_one = np.sum(pulse ** 2) * time_step
    output_for_zero = -output_for_one if code_name.startswith("Polar") else 0.0
    threshold = (output_for_one + output_for_zero) / 2   

    sent_bits = random_generator.integers(0, 2, number_of_bits)
    clean_signal = build_waveform_per_bit(sent_bits, code_name, amplitude)
    received_signal = clean_signal + noise_std * random_generator.standard_normal(clean_signal.shape)
    matched_filter_output = received_signal @ pulse * time_step    # this  correlate each bit with thepulse
    decided_bits = (matched_filter_output > threshold).astype(int)
    return np.mean(decided_bits != sent_bits)

#######################################################################################################

# it generates an eye diagram, a classic tool for visualizing signal quality. 
# It chops the long continuous signal into overlapping two bit chunks and draws them all on top of each other. 
# A wide openeye means its easy to distinguish a 1 from a 0; closed eye means noise or interference is making it difficult for us to know.

def draw_eye(axis, signal, max_traces=300):
    """Overlay many 2-bit-long slices of the signal on top of each other."""
    usable_length = (len(signal) // samples_per_bit) * samples_per_bit
    rows = signal[:usable_length].reshape(-1, samples_per_bit)
    traces = np.hstack([rows[:-1], rows[1:]])[2:2 + max_traces]
    time_axis = np.arange(2 * samples_per_bit) / samples_per_bit
    for trace in traces:
        axis.plot(time_axis, trace, color="tab:blue", alpha=0.15, linewidth=0.8)
######################################################################################################


# ============================================================================
# PART A: line coding and PSD
# ============================================================================
print("PART A: line coding and PSD")

# --- A1. time domain for a short bit pattern ---

# First, we create a specific short sequence of 1s and 0s so the visual 
# shape of the signals can be easily examined. Thenwe will set up a blank 
# canvas with four stacked, empty graphs sharing the same x-axis, one 
# for each of the four linecodes we are testing.
short_bits = np.array([1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0])
figure_a1, axes_a1 = plt.subplots(4, 1, figsize=(10, 8), sharex=True)

# We also lock the top andbottom zoom limits so all four graphs share the exact 
# same vertical scale, and draw faint dashed vertical lines at the exact starttand 
# end of every single bitto make it easy to see where the bit boundaries fall
for axis, code_name in zip(axes_a1, line_codes):
    waveform = build_waveform(short_bits, code_name, amplitude_A)
    time_axis = np.arange(len(waveform)) / samples_per_bit * bit_period
    axis.step(time_axis, waveform, where="post", linewidth=2)
    axis.set_ylabel(code_name)
    axis.set_ylim(-1.5 * amplitude_A, 1.5 * amplitude_A)
    axis.grid(True, alpha=0.3)
    for boundary in range(len(short_bits) + 1):             # dashed line at every bit boundary
        axis.axvline(boundary * bit_period, color="gray", linestyle="--", linewidth=0.6)

# Finally printing the actual 1 or 0 text at the very top of the first graph 
# so the viewer can match the physical wave to the digital data 
for index, bit_value in enumerate(short_bits):
    axes_a1[0].text((index + 0.5) * bit_period, 1.25 * amplitude_A, str(bit_value), ha="center")
axes_a1[-1].set_xlabel("t / Tb")
axes_a1[0].set_title("Line-coded waveforms for bits 1 0 1 1 0 0 1 0 1 1 0")
figure_a1.tight_layout()


# --- A2. PSD of each code (Welch estimate on a long random bit stream) ---

# To get a smooth and mathematically accurate frequency profile, we first 
# generate a massive, random stream of 200,000 bits.
psd_bits = random_generator.integers(0, 2, 200_000)
sampling_frequency = samples_per_bit / bit_period
long_waveforms = {}
figure_a2, axis_a2 = plt.subplots(figsize=(10, 5))

#  we translate that massive bit 
# sequence into a long, continuous physical signal. Then use Welch's method 
# to calculate the Power Spectral Density, which figures out how much of the 
# signal's energy exists at each different frequency. 
for code_name in line_codes:
    long_waveform = build_waveform(psd_bits, code_name, amplitude_A)
    long_waveforms[code_name] = long_waveform
    # detrend=False so the DC spike of the unipolar codes is not removed
    frequencies, psd_values = welch(long_waveform, fs=sampling_frequency,
                                    nperseg=samples_per_bit * 512, return_onesided=False,
                                    scaling="density", detrend=False)
#shifting the zero frequency component to the center of the spectrum for better visualization.
    frequencies = np.fft.fftshift(frequencies)
    psd_values = np.fft.fftshift(psd_values)
    axis_a2.plot(frequencies, 10 * np.log10(psd_values + 1e-12), label=code_name, linewidth=1.2)


axis_a2.set_xlim(-6 / bit_period, 6 / bit_period)
axis_a2.set_ylim(-70, 10)
axis_a2.set_xlabel("frequency  (f * Tb)")
axis_a2.set_ylabel("PSD (dB)")
axis_a2.set_title("PSD of the four line codes (A = 1, Tb = 1)")
axis_a2.grid(True, alpha=0.3)
axis_a2.legend()
figure_a2.tight_layout()


# --- A3. numbers for the comparison ---

# we create three dictionaries to store the exact textbook math formulas 
# for the four line codes. We record the theoretical average power, the 
# theoretical DC voltage offset, and the frequency 
# where the signal hits zero power for the first time.
theory_power = {"Unipolar NRZ": amplitude_A**2 / 2, "Unipolar RZ": amplitude_A**2 / 4,
                "Polar NRZ": amplitude_A**2, "Polar RZ": amplitude_A**2 / 2}
theory_dc = {"Unipolar NRZ": amplitude_A / 2, "Unipolar RZ": amplitude_A / 4,
             "Polar NRZ": 0.0, "Polar RZ": 0.0}
first_null = {"Unipolar NRZ": 1 / bit_period, "Unipolar RZ": 2 / bit_period,
              "Polar NRZ": 1 / bit_period, "Polar RZ": 2 / bit_period}

print(f"{'Line code':<14}{'Pavg sim':>10}{'Pavg th':>10}{'DC sim':>9}{'DC th':>8}{'First-null BW':>16}")

# we calculate thesimulated average power by squaring the voltage and finding the mean. 
# We calculate the simulated DC offset by taking the simple average of 
# the raw voltage across the whole signal.
for code_name in line_codes:
    long_waveform = long_waveforms[code_name]
    print(f"{code_name:<14}{np.mean(long_waveform ** 2):>10.3f}{theory_power[code_name]:>10.3f}"
          f"{np.mean(long_waveform):>9.3f}{theory_dc[code_name]:>8.3f}"
          f"{first_null[code_name]:>13.1f}/Tb")

# ============================================================================
# PART B: AWGN, matched filter, ML detection, BER, eye diagrams, A vs 2A
# ============================================================================
print()
print("PART B: AWGN channel, matched filter, ML detection, BER")

number_of_ber_bits = 500_000

# --- B1. BER vs Eb/N0 for the four codes ---

#We loop through different Signal to Noise Ratios. For each noise level,    we calculate
# exactly how much background noise to inject based on the code's bit energy. 
# Then, we run the simulation to count the actual errors and calculate the 
# mathematically perfect error rate to compare against.
eb_n0_dB_values = np.arange(0, 11, 1)
ber_sim = {name: [] for name in line_codes}
ber_theory = {name: [] for name in line_codes}
for code_name in line_codes:
    eb = energy_per_bit(code_name, amplitude_A)
    for eb_n0_dB in eb_n0_dB_values:
        noise_N0 = eb / 10 ** (eb_n0_dB / 10)
        ber_sim[code_name].append(simulate_ber(code_name, amplitude_A, noise_N0, number_of_ber_bits))
        ber_theory[code_name].append(theoretical_ber(code_name, amplitude_A, noise_N0))

#we plot the Bit Error Rate curves. Because error rates drop exponentially, we use a logarithmic scale for the y-axis. 
figure_b1, axis_b1 = plt.subplots(figsize=(9, 6))
marker_style = {"Unipolar NRZ": "o", "Unipolar RZ": "s", "Polar NRZ": "^", "Polar RZ": "v"}
for code_name in line_codes:
    simulated = np.array(ber_sim[code_name])
    has_errors = simulated > 0                     # zero-error points can't be shown on a log axis
    axis_b1.semilogy(eb_n0_dB_values[has_errors], simulated[has_errors], marker_style[code_name],
                     markerfacecolor="none", label=f"{code_name} (sim)")
    axis_b1.semilogy(eb_n0_dB_values, ber_theory[code_name], "--", linewidth=1,
                     label=f"{code_name} (theory)")
axis_b1.set_ylim(1e-6, 1)
axis_b1.set_xlabel("Eb/N0 (dB)")
axis_b1.set_ylabel("Bit error rate")
axis_b1.set_title("BER vs Eb/N0 over AWGN (matched filter + ML detection)")
axis_b1.grid(True, which="both", alpha=0.3)
axis_b1.legend(ncol=2, fontsize=8)
figure_b1.tight_layout()

print("BER table (simulated / theory):")
print(f"{'Eb/N0 (dB)':<12}" + "".join(f"{name:>26}" for name in line_codes))
for index, eb_n0_dB in enumerate(eb_n0_dB_values):
    row = f"{eb_n0_dB:<12}"
    for code_name in line_codes:
        row += f"{ber_sim[code_name][index]:>13.2e} /{ber_theory[code_name][index]:>9.2e}"
    print(row)

# --- B2. Eye diagrams at Eb/N0 = 8 dB (received signal and matched filter output) ---

# This section creates visual "eye diagrams" to show how noise distorts the signal. 
# We lock the noise level to 8 dB. For each, we generate a noisy signal 
# representing what arrives at the receiver. We also pass that noisy signal through a simulated matched filter.

eye_eb_n0_dB = 8
figure_b2, axes_b2 = plt.subplots(2, 4, figsize=(16, 7))
for column, code_name in enumerate(line_codes):
    noise_N0 = energy_per_bit(code_name, amplitude_A) / 10 ** (eye_eb_n0_dB / 10)
    time_step = bit_period / samples_per_bit
    noise_std = np.sqrt(noise_N0 / (2 * time_step))
    eye_bits = random_generator.integers(0, 2, 400)
    clean_signal = build_waveform(eye_bits, code_name, amplitude_A)
    noisy_signal = clean_signal + noise_std * random_generator.standard_normal(clean_signal.shape)
    # matched filter = convolution with the time-reversed pulse
    pulse_reversed = make_one_pulse(code_name, amplitude_A)[::-1]
    filtered_signal = np.convolve(noisy_signal, pulse_reversed)[:len(noisy_signal)] * time_step
    draw_eye(axes_b2[0, column], noisy_signal)
    # shift the matched filter output so the decision instant (end of bit) lands at the bit start
    draw_eye(axes_b2[1, column], filtered_signal[samples_per_bit - 1:])
    axes_b2[0, column].set_title(f"{code_name}\nreceived signal r(t)")
    axes_b2[1, column].set_title("matched filter output z(t)")
    axes_b2[1, column].set_xlabel("t / Tb  (decision instants at 0 and 1)")
    axes_b2[0, column].set_xlabel("t / Tb")
    axes_b2[0, column].grid(True, alpha=0.3)
    axes_b2[1, column].grid(True, alpha=0.3)
figure_b2.suptitle(f"Eye diagrams at Eb/N0 = {eye_eb_n0_dB} dB")
figure_b2.tight_layout()

# --- B3. Effect of A -> 2A at the SAME noise level ---

# N0 stays fixed, only the transmit level changes. 
# Here we test what happens if wee simply turn up the transmittion power. 
# We lock the background noise at a specific physical levelwe run the 
# simulation twice: once with the normal amplitude (A) and once with double 
# the amplitude (2A).

amplitude_2A = 2 * amplitude_A
reference_dB_values = np.arange(-6, 9, 1)      
ber_A = {name: [] for name in line_codes}
ber_2A = {name: [] for name in line_codes}
theory_A = {name: [] for name in line_codes}
theory_2A = {name: [] for name in line_codes}
for code_name in line_codes:
    reference_energy = energy_per_bit(code_name, amplitude_A)
    for reference_dB in reference_dB_values:
        fixed_N0 = reference_energy / 10 ** (reference_dB / 10)
        ber_A[code_name].append(simulate_ber(code_name, amplitude_A, fixed_N0, number_of_ber_bits))
        ber_2A[code_name].append(simulate_ber(code_name, amplitude_2A, fixed_N0, number_of_ber_bits))
        theory_A[code_name].append(theoretical_ber(code_name, amplitude_A, fixed_N0))
        theory_2A[code_name].append(theoretical_ber(code_name, amplitude_2A, fixed_N0))

figure_b3, axes_b3 = plt.subplots(2, 2, figsize=(12, 8), sharex=True, sharey=True)
for axis, code_name in zip(axes_b3.ravel(), line_codes):
    for simulated_list, theory_list, label, color in [
            (ber_A[code_name], theory_A[code_name], "A", "tab:blue"),
            (ber_2A[code_name], theory_2A[code_name], "2A", "tab:red")]:
        simulated = np.array(simulated_list)
        has_errors = simulated > 0
        axis.semilogy(reference_dB_values[has_errors], simulated[has_errors], "o", color=color,
                      markerfacecolor="none", label=f"{label} (sim)")
        axis.semilogy(reference_dB_values, theory_list, "--", color=color, label=f"{label} (theory)")
    axis.set_title(code_name)
    axis.set_ylim(1e-6, 1)
    axis.grid(True, which="both", alpha=0.3)
    axis.legend(fontsize=8)
for axis in axes_b3[1]:
    axis.set_xlabel("Eb/N0 of the A-signal (dB), N0 fixed")
for axis in axes_b3[:, 0]:
    axis.set_ylabel("Bit error rate")
figure_b3.suptitle("Doubling the transmit level (A -> 2A) at fixed noise")
figure_b3.tight_layout()

print(f"\nA vs 2A at fixed noise (Eb/N0 gain from doubling amplitude = {20 * np.log10(2):.2f} dB)")
print(f"{'Ref Eb/N0 (dB)':<16}" + "".join(f"{name + ' A':>15}{name + ' 2A':>16}" for name in line_codes))
for index, reference_dB in enumerate(reference_dB_values):
    row = f"{reference_dB:<16}"
    for code_name in line_codes:
        row += f"{ber_A[code_name][index]:>15.2e}{ber_2A[code_name][index]:>16.2e}"
    print(row)

plt.show()