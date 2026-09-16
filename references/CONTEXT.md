# PyMorphosonic Domain Glossary

This glossary defines the vocabulary used for the ultrasound-cavitation fibre
simulation step. It describes domain concepts, not service implementation.

| term | definition |
| --- | --- |
| acoustic carrier frequency (`f_US`) | Frequency of the sinusoidal ultrasound wave. It controls the acoustic-cycle duration used by SONIC's effective dynamics. |
| acoustic pressure amplitude (`A`) | Peak pressure amplitude of the ultrasound drive, in Pa. In a distributed exposure it is the reference amplitude multiplied by each compartment's relative spatial value. |
| acoustic pressure field | Spatial distribution of acoustic pressure over the tissue or model. A nodewise pressure field is this distribution sampled at fiber compartments. |
| action potential (AP) | Regenerative membrane-voltage event that can propagate along an excitable fiber. |
| axial current | Intracellular current flowing between adjacent compartments because their intracellular/effective potentials differ. |
| bilayer sonophore | Hypothesized nanoscale cavity within a membrane lipid bilayer. In NICE, acoustic pressure drives its periodic deflection and thereby changes membrane capacitance. |
| CAP (compound action potential) | Extracellular signal formed by the superposed activity of many nerve fibers at a recording electrode. |
| chronaxie | Pulse duration at which the excitation threshold is twice the rheobase. It characterizes a strength-duration curve. |
| compartment | A spatially discrete model element with electrical state and membrane properties. A node of Ranvier or an unmyelinated cable segment can be a compartment. |
| cycle averaging | Replacing the rapidly oscillating, within-carrier-cycle mechanics/electrics with quantities averaged over one acoustic period. |
| effective membrane dynamics | SONIC's slow-scale electrical dynamics, driven by cycle-averaged membrane voltage and ion-channel rates rather than explicit acoustic-cycle oscillations. |
| fiber | A modeled peripheral axon. Use `fiber` for the biological/model entity and `axon` only where an external API or file format uses that term. |
| fiber diameter (`D_fiber`) | Diameter used to select morphology and biophysics. It affects myelinated internode spacing and unmyelinated compartment resolution. |
| gamma (`gamma`) | Dimensionless relative pressure drive for a node, normally `local_pressure / pressure_reference`. It describes field shape, not an independent physical pressure. |
| intramembrane cavitation | The candidate mechanism in which acoustic forcing of bilayer sonophores modulates membrane capacitance and can alter neural excitability. |
| lookup table | Precomputed SONIC effective variables indexed by physical/model parameters and interpolated during a simulation. |
| LIFUS | Low-intensity focused ultrasound stimulation: ultrasound exposure intended to modulate neural activity without the tissue-ablation objective of high-intensity focused ultrasound. |
| membrane charge density (`Qm`) | Electrical charge per membrane area. SONIC uses it as a smooth state variable while voltage can oscillate with capacitance. |
| membrane capacitance (`Cm`) | Membrane charge-storage capacity per area. Under NICE/SONIC, sonophore deflection makes it time varying. |
| MorphoSONIC | Framework that incorporates SONIC effective dynamics into morphologically structured, multi-compartment neuron/fiber models in NEURON. |
| myelinated fiber | Fiber with insulating internodes and active nodes of Ranvier. In this project it is represented by the SENN/SennFiber model. |
| NICE | Neuronal Intramembrane Cavitation Excitation: the temporally detailed model/hypothesis that resolves acoustic-cycle sonophore dynamics. |
| node model | Single active compartment placed under the stimulus peak. It is used to study local excitability independently of propagation along a full fiber. |
| node of Ranvier | Unmyelinated gap between myelin internodes containing active ion channels in a myelinated fiber model. |
| nodewise drive | The acoustic amplitude delivered to every simulated node or compartment. In this project it is `A * gamma_node`. |
| peak pressure | Maximum instantaneous pressure magnitude of an acoustic waveform. It is distinct from RMS pressure. |
| pressure envelope | Slow variation of acoustic amplitude over time, such as transducer ramp-up, a rectangular gate, and ring-down. It is distinct from the high-frequency carrier. |
| pressure reference | The fixed physical peak used to turn a nodewise pressure field into gamma values. It must be common to every partition of a population if amplitudes are comparable. |
| pulsed protocol | Temporal specification of ultrasound-on and ultrasound-off intervals. In PySONIC, `PulsedProtocol(tpulse, toffset)` defines the pulse and following off period. |
| pulse width (`tpulse`) | Duration of one ultrasound-on segment. LMS experimental conditions use 1, 5, and 10 ms. |
| PySONIC | Python implementation of the SONIC model and associated protocols/effective dynamics. |
| PyMorphosonic service | LMS pipeline service that receives a generated simulation bundle, runs the embedded PySONIC/MorphoSONIC program, and emits fiber simulations. |
| recruitment | A fiber being activated by a given stimulus condition. A recruitment fraction is the proportion activated in a defined fiber population/bin. |
| rheobase | Asymptotic threshold amplitude required for excitation at long pulse duration. |
| SENN | Spatially Extended Nonlinear Node model used for myelinated fibers. The LMS/PyMorphoSONIC class is `SennFiber`. |
| sonophore coverage (`fs`) | Fraction of a modeled membrane assumed to contain active sonophores. It is a biophysical model assumption, not an acoustic field measurement. |
| sonophore radius (`a`) | Radius of a bilayer sonophore, in meters or nm. It is a SONIC lookup/model parameter. |
| SONIC | Multi-Scale Optimized Neuronal Intramembrane Cavitation model. It cycle-averages NICE mechanics to simulate neural-scale responses efficiently. |
| spatial pressure profile | Pressure magnitude along/across a fiber. The MorphoSONIC reference cases use a Gaussian profile; LMS samples its k-Wave field directly at nodes. |
| strength-duration curve | Excitation threshold amplitude plotted against pulse width. Its long-pulse asymptote is rheobase and its twice-rheobase duration is chronaxie. |
| Sundt model | Continuous-neurite unmyelinated axon model used by MorphoSONIC. The LMS/PyMorphoSONIC class is `UnmyelinatedFiber`. |
| unmyelinated fiber | Fiber lacking myelin internodes and represented by a continuous active cable subdivided into short compartments. |

## Canonical distinctions

- **Pressure field vs pressure envelope:** the field varies over space; the
  envelope varies over time. A steady spatial field plus a rectangular envelope
  is not a measured time-resolved pressure field.
- **Absolute amplitude vs gamma:** `A` has physical units (Pa); `gamma` is a
  relative, dimensionless spatial multiplier. Gamma must not be mistaken for a
  pressure value.
- **NICE vs SONIC:** NICE resolves every acoustic cycle; SONIC is its
  cycle-averaged approximation.
- **SONIC/PySONIC vs MorphoSONIC:** SONIC/PySONIC supplies effective membrane
  dynamics; MorphoSONIC applies them to spatial multi-compartment morphologies.
- **Fiber activation vs CAP:** activation is a per-fiber model outcome; a CAP is
  the extracellular aggregate of many fibers after propagation and recording
  geometry are considered.
