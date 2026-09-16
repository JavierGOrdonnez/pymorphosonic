# SONIC and MorphoSONIC Reference Guide

This directory preserves the two papers underlying the PyMorphosonic step and
maps their model terminology to the LMS Ultrasound Pipeline. The papers model
intramembrane cavitation as a candidate mechanism; they do not establish it as
the experimentally proven mechanism of ultrasound neuromodulation.

## Local copies

| file | version | citation and source |
| --- | --- | --- |
| `references/lemaire-2019-sonic-accepted-manuscript.pdf` | Author-deposited accepted manuscript, CC BY-NC-ND | Lemaire T, Neufeld E, Kuster N, Micera S. *Understanding ultrasound neuromodulation using a computationally efficient and interpretable model of intramembrane cavitation.* Journal of Neural Engineering. 2019;16:046007. DOI: [10.1088/1741-2552/ab1685](https://doi.org/10.1088/1741-2552/ab1685). [EPFL record](https://infoscience.epfl.ch/handle/20.500.14299/159339). |
| `references/lemaire-2021-morphosonic.pdf` | Published version, CC BY 4.0 | Lemaire T, Vicari E, Neufeld E, Kuster N, Micera S. *MorphoSONIC: A morphologically structured intramembrane cavitation model reveals fiber-specific neuromodulation by ultrasound.* iScience. 2021;24:103085. DOI: [10.1016/j.isci.2021.103085](https://doi.org/10.1016/j.isci.2021.103085). [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC8456061/); [EPFL published PDF record](https://infoscience.epfl.ch/handle/20.500.14299/182473). |

The original 2019 publisher PDF requires a subscription. The local copy is the
authors' accepted manuscript, which contains the technical model description.

## 2019: SONIC / PySONIC

### Purpose

The detailed NICE model resolves acoustic-cycle-scale oscillation of bilayer
sonophores and resulting membrane-capacitance changes. This is numerically
stiff: acoustic cycles occur on microsecond scales while membrane charge and
ion-channel dynamics relevant to neural responses evolve on millisecond
scales. SONIC is the multi-scale approximation that removes the need to
resolve every acoustic cycle during a neural simulation.

### Technical mechanism

1. NICE represents a bilayer sonophore as a nanoscale intramembrane cavity.
   An acoustic pressure wave drives its periodic deflection, changing local
   membrane capacitance.
2. SONIC uses membrane charge density rather than voltage as an electrical
   state variable. Voltage still oscillates through `Vm = Qm / Cm`, but charge
   and gating variables evolve comparatively smoothly.
3. For each mechanical limit cycle, SONIC averages effective membrane voltage
   and ion-channel rate constants over one carrier period.
4. The averaged quantities are stored in lookup tables and interpolated while
   the coarse electrophysiological equations are integrated.

The published table construction varies sonophore radius `a`, carrier frequency
`f_US`, acoustic pressure amplitude `A`, and membrane charge density `Qm`.
Pulse duration, PRF, and duty cycle are protocol inputs: they select the
sequence of ultrasound-on and ultrasound-off effective dynamics rather than
adding lookup-table axes. During an off interval, the `A = 0` effective tables
are used.

### Reported lookup and integration choices

The paper's reference tables used:

| parameter | values reported in the paper |
| --- | --- |
| sonophore radius | 16, 32, 64 nm |
| carrier frequency | 20, 100, 500 kHz; 1, 4 MHz |
| pressure amplitude | zero plus 50 log-spaced values from 0.1 to 600 kPa |
| charge grid | cell-specific physiological `Qm` range, 1 nC/cm2 resolution |
| SONIC integration step | 50 us |

SONIC reported more than three orders of magnitude lower runtime than detailed
NICE at 500 kHz. This is an approximation with stated validity limits: it can
lose accuracy when electrical time constants approach the acoustic period,
particularly at low carrier frequency or for fast spatial charge
redistribution. The paper itself validates point-neuron and nanoscale
two-compartment cases; it does not validate a full peripheral-fibre model.

## 2021: MorphoSONIC

### Purpose

MorphoSONIC incorporates SONIC's effective membrane dynamics into
multi-compartment peripheral axon models executed with NEURON. It evaluates
fiber-specific ultrasound responses under the NICE/SONIC hypothesis.

### Fibre models

| population | model | morphology and dynamics |
| --- | --- | --- |
| myelinated | SENN / `SennFiber` | Reilly et al. spatially extended nonlinear-node model. Active nodes of Ranvier use Frankenhaeuser-Huxley currents; internodes are axial resistors. |
| unmyelinated | Sundt / `UnmyelinatedFiber` | Sundt et al. continuous-neurite cable with active membrane compartments connected by axial resistors. |

The paper uses 36 C and a `Q10 = 3` kinetics correction. The relevant spatial
rules are an internodal relation `L = 100 * D_fiber` for myelinated fibers and
an unmyelinated maximum compartment length
`min(16.4 * D_fiber + 9.1 um, 22 um)` for the reported 0.5-1.5 um fit range.

### Figure 3 reference exposure

| parameter | myelinated case | unmyelinated case |
| --- | --- | --- |
| representative diameter | 10 um | 0.8 um |
| pulse duration | 1 ms | 10 ms |
| pressure profile | 5 mm-wide Gaussian, aligned with fiber | same as myelinated |
| peak pressure | 120 kPa | 120 kPa |
| carrier frequency | 500 kHz | 500 kHz |

The unequal pulse widths are deliberate: the paper selects durations in each
fiber type's rheobase regime. It reports a much faster initial 5 mV normalized
charge build-up in the representative myelinated fibre (9 us) than in the
unmyelinated fibre (1.7 ms).

### Figure 4 strength-duration parameters

| figure panel | parameters |
| --- | --- |
| 4A-C, electrical comparison | 10 um myelinated and 0.8 um unmyelinated reference fibers; 5 mm Gaussian voltage field. Width sweep: 1-10 mm. Diameter sweep: myelinated 5-20 um, unmyelinated 0.2-1.5 um. |
| 4D, ultrasound comparison | 5 mm Gaussian pressure field; `f_US = 500 kHz`; `a = 32 nm`; sonophore coverage `fs = 80%`; full-fiber and stimulus-peak node models. |
| 4E-F | Ultrasound width sweep 1-10 mm and the same physiological diameter ranges. |
| 4G-I | Node-model sweeps: frequency 20 kHz-4 MHz; sonophore radius 16-64 nm; coverage 50-100%. |
| all Figure 4 curves | pulse duration sweep 10 us-1 s; thresholds found by binary search. |

For the reference model, ultrasound excitation is primarily local to the
membrane under the pressure peak: full-fiber and isolated-node strength-duration
curves are similar. The paper predicts that myelinated fibers are easier to
recruit with short pulses, while unmyelinated fibers can have lower thresholds
for pulses at or above about 10 ms. These are model predictions, not a direct
experimental calibration.

## Relationship between the papers

```text
NICE hypothesis
  -> SONIC / PySONIC (2019): cycle-average the fast electromechanics
     -> MorphoSONIC (2021): apply SONIC to spatial, multi-compartment axons
        -> LMS pipeline: construct real-geometry nodewise pressure drives
           -> execute SennFiber or UnmyelinatedFiber simulations
```

SONIC supplies the effective cavitation dynamics and lookup-table machinery.
MorphoSONIC supplies the NEURON-compatible spatial cable implementation for
SENN and Sundt axons. The LMS pipeline supplies an anatomically situated fibre
population and a k-Wave-derived pressure field, then invokes the installed
PySONIC/MorphoSONIC packages through the PyMorphosonic service.

## LMS implementation mapping

| paper concept | LMS implementation |
| --- | --- |
| `a`, sonophore radius | `SONOPHORE_RADIUS`, default `32e-9` m in `../NeuronSim/src/main.py`. |
| `fs`, sonophore coverage | `SONOPHORE_FS`, normal default `0.8`; the experimental subsampled runner explicitly uses `0.4` in `../scripts/run_acoustic_subsampled.sh`. This is a model parameter and must be retained in condition provenance. |
| `f_US` | `FREQ`, default `500e3` Hz in `../NeuronSim/src/main.py`. |
| local pressure amplitude | `ToPymorphosonic` samples the k-Wave focal-plane peak/RMS field at every axon node and writes `pressure_at_nodes.pkl`. |
| distributed drive | `NeuronSim` normalizes per-node pressures into `gamma_dicts` and the `GammaAcousticSource` applies `A * gamma` per node. |
| pulse protocol | `PulsedProtocol(tpulse, toffset)` in the generated `../NeuronSim/src/template_neuron_sim.txt`. |
| fibre type | `SennFiber` for `Myel`; `UnmyelinatedFiber` for `Unmyel` in the same template. |

The pipeline's 1, 5, and 10 ms conditions are encoded as seconds and passed to
`TPULSE`. Its acoustic field solve is instead a short 100 us sinusoidal k-Wave
run whose output is used as a spatial pressure map. The neural duration sweep
therefore applies a rectangular temporal envelope to that map. This is a
quasi-steady field approximation, not a simulation of a duration-specific
transducer pressure envelope.

## Interpretation safeguards

- Treat NICE, SONIC, and MorphoSONIC as candidate-mechanism models, not as an
  experimentally established causal mechanism.
- Do not compare conditions with different `fs`, `a`, `f_US`, pressure
  reference, integration step, or execution route without recording those
  differences.
- A node's drive must retain an absolute-pressure reference. Per-chunk
  re-normalization changes the physical meaning of a shared nominal amplitude.
- The current LMS experimental documentation identifies a rectangular pulse
  envelope as a plausible source of onset-transient disagreement with recorded
  CAPs; see `../CAP_INVERSE_METHODS.md`.
- The MorphoSONIC Figure 3 1 ms and 10 ms examples are fiber-specific reference
  cases. They should not be read as a recommendation to omit the 5 ms
  experimental condition.

## Primary sources

- Lemaire et al. (2019), sections 2.2-2.3, 3.2-3.3, and 4.6 in the local
  accepted manuscript.
- Lemaire et al. (2021), Results, Figures 2-4, and STAR Methods in the local
  published paper and [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC8456061/).
