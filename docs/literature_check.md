# Literature check

Release 1.1.0 was checked against published values on 2026-12-22. Only three of the sources behind the table were read in full. The rest were read as abstracts, search extracts or patents, and are marked so. **A value inside a published range is plausible. It is not evidence of accuracy on any plant.**

## 1. Default batch against published ranges

| Quantity | Model | Published range | Result | Source |
|---|---:|---:|---|---|
| O2 uptake, slag blow, % | 91.9 | 90.0 to 95.0 | inside | Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013; Tan P., PS Converting Centennial, TMS 2009, 273-295 (extract) |
| O2 uptake, copper blow, % | 85.5 | 75.0 to 90.0 | inside | Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013; Tan P., PS Converting Centennial, TMS 2009, 273-295 (extract); Aminizadeh and Mansouri, Proc. IMechE E 221 (2007) 129-138 (extract) |
| Blister S, wt% | 0.025 | 0.010 to 0.030 | inside | Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013; Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| Blister O, wt% | 0.38 | 0.30 to 0.50 | inside | Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| Fe/SiO2 of skimmed slag | 2.00, 2.09, 2.38 | 1.40 to 2.50 | inside | Cardona N. et al., JOM 64 (2012) 546-550 (extract); Rebolledo S. et al., Molten Slags, Fluxes and Salts 2000, paper 168 |
| Fe3O4 in skimmed slag, wt% | 11.5, 14.8, 20.9 | 13.0 to 25.4 | partly inside | Tan P., PS Converting Centennial, TMS 2009, 273-295 (extract) |
| Cu in slag-blow slag, wt% | 3.13, 3.38, 1.91 | 2.00 to 8.00 | partly inside | Copper content of slag in a PS converter, Molten Slags 2000, paper 169 (extract); Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013 |
| Blast per open tuyere, Nm³/min | 14.1, 15.0 | 11.7 to 15.7 | inside | Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| Blast rate, Nm³/min | 620, 660 | 600 to 850 | inside | Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract); Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013 |
| Blast O2, % | 22.5, 25.0 | 21.0 to 28.0 | inside | Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| Mean blowing temperature, °C | 1,246, 1,248 | 1,180 to 1,250 | inside | Cardona N. et al., JOM 64 (2012) 546-550 (extract); Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| SO2 after the hood, blowing, vol% | 6.36, 9.44 | 8.00 to 10.0 | partly inside | Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 (extract) |
| Slag viscosity at 1250 C, no solids, Pa s | 0.076 | 0.060 to 0.10 | inside | Fayalite slag viscosity, Metall. Mater. Trans. B, 2025 (extract) |
| Heat of FeS + 1.5 O2, 1500 K, MJ/kmol | -484 | -486 to -439 | inside | Manríquez et al., Chem. Eng. Trans. 57 (2017) 1255-1260 |
| Heat of Cu2S + O2, 1500 K, MJ/kmol | -223 | -228 to -206 | inside | Manríquez et al., Chem. Eng. Trans. 57 (2017) 1255-1260 |

Several values are given where the batch has several skims or blows. The reaction-heat bands are ±5 % around one published value whose temperature was not stated, and the viscosity band is ±25 % around one value. Those bands are ours.

## 2. What changed in release 1.1.0

| Item | 1.0.0 | 1.1.0 | Reason |
|---|---|---|---|
| Oxygen uptake, slag blow | 88 % average | 92 % average (NTU 3.3) | 90–95 % published |
| Oxygen uptake, copper blow | 85 % average, same NTU as the slag blow | 85 % average, own factor (0.83 × NTU) | 75–90 % published, 85 % in the plant estimate; the old value already agreed |
| Blister S | 0.008 % | 0.025 % | 0.023 % on the plant cycle |
| SO₂ pressure with the blast off | 0.05 atm | 1 atm | SO₂ must form bubbles; the old value removed S during the hold |
| Droplets in slag | Held until they settled | Exchanged continuously with the bath | Old matte droplets fell back at the end and raised S in the copper |
| Melt emissivity; hood temperature | 0.75; 650 K | 0.80; 873 K | Values used by Lennartsson (2013) after Kyllo and Richards (1991) |
| Working-lining heat capacity | 1,050 J/kg K | 960 J/kg K | Lennartsson (2013) |
| Magnetite advisory level | 24 % | 26 % | Plant slags reach 25.4 % |
| Tuyere accretion growth | No effect of enrichment | Falls to zero at 36 % O₂ | Trend from Bustos et al. (1988); the linear shape is ours |
| Coolant start, slag and copper blow | 1,215 and 1,233 °C | 1,197 °C for both | Brings mean blowing temperature into 1,180–1,250 °C |

The controller changed too, though not because of the literature. When the bath is above its temperature limit it now offers advice that brings it back. Release 1.0.0 stopped advising at that point.

## 3. One published copper blow

Charge 860 in Lennartsson (2013, Tables 4 to 10) is the only cycle found with enough detail. The model blew the same copper, with the same blast rate, enrichment and 115 t of cold charge, to the reported 230 ppm S.

| Case | Blast needed, Nm³ | Plant blast, Nm³ | Difference | Uptake | End temperature |
|---|---:|---:|---:|---:|---:|
| All matte copper as Cu₂S | 202,400 | 211,327 | -4.2 % | 84 % | 1,086 °C |
| Sulfur as assayed in white metal | 189,200 | 211,327 | -10.5 % | 84 % | 1,083 °C |

- **Blast: 4 to 10 % below the plant.** Matte sulfide accounts for only 74 to 79 % of the oxygen the plant blew. With the plant's own 85 % uptake, the rest would have gone to something else, such as impurities in the cold charge, which the model does not include. The uptake is that plant's estimate, so this is a consistency check and not an independent validation.
- **Temperature: the model ends near 1,086 °C, too cold to tap.** The reported figures themselves do not close with clean, cold copper. Oxidising all the Cu₂S releases about 370 GJ. Heating the reported blast takes about 353 GJ and losses about 18 GJ, so nothing is left for the 85 GJ that 115 t of cold copper needs. This holds at any uptake.
- **Likely reading:** the cold charge was warm, or it reacted and released heat. That would also explain the extra oxygen. The thesis describes it as scrap and rejected or spent anodes, without an analysis or temperature, so this stays open.
- The slag blows were not compared, because the Fe and S contents of the mattes were not reported.
- Assumption: Vessel size is not reported; the 'large' preset was used.
- Assumption: Starting temperature 1220 C is assumed.
- Assumption: All matte copper reaches the copper blow.
- Assumption: Cold charge is treated as clean copper in eleven equal loads.
- Assumption: Pb, Zn, residual slag and the 7 t of copper-blow slag are ignored.

## 4. Values not adopted

- **Copper-dependent activity coefficient for CuO₀.₅**, γ = 77.66 (mass % Cu)^−0.98. It gives almost the same activity, 0.83 to 0.90, from 1 to 28 % Cu. An activity that does not depend on content cannot be right for this use, so the relation was probably misread from its abstract. The model keeps a constant, marked for calibration.
- **65 % and 92 % uptake for subsonic and sonic blowing** on a small PGM converter (Chibwe et al. 2015). The open text of the paper gives no such figures.
- **SiO₂/Fe near 0.96** in Lennartsson (2013). That slag reflects an unusual feed. The model keeps 0.56 as a site setting.

## 5. No published value found

These stay as tuned demonstration values and must be calibrated on plant data:

- NTU exponents and activation energy
- Path weights for Cu2S, FeO and dissolved oxygen
- Magnetite, exchange, desulfurisation, flux and coolant rate constants
- Resting entrainment and settling time
- Activity coefficient of FeO
- Magnetite solubility and liquidus
- MgO solubility and wear rate
- Brick conductivity and bath-side heat transfer
- Hood capture and dust load
- Heat and entropy of liquid Cu2S

## 6. Sources

| Source | Read | Link |
|---|---|---|
| Lennartsson A., Licentiate thesis, Luleå University of Technology, 2013 | in full | https://www.diva-portal.org/smash/get/diva2:998911/FULLTEXT01.pdf |
| Rebolledo S. et al., Molten Slags, Fluxes and Salts 2000, paper 168 | in full | https://www.pyro.co.za/MoltenSlags2000/pdfs/168.pdf |
| Manríquez et al., Chem. Eng. Trans. 57 (2017) 1255-1260 | in full | https://www.cetjournal.it/index.php/cet/article/view/CET1757210 |
| Tan P., PS Converting Centennial, TMS 2009, 273-295 | extract only | https://www.researchgate.net/publication/289619245_Applications_of_thermo-chemical_and_thermo-physical_modeling_in_the_copper_converter_industries |
| Aminizadeh and Mansouri, Proc. IMechE E 221 (2007) 129-138 | extract only | https://doi.org/10.1243/09544089JPME118 |
| Cardona N. et al., JOM 64 (2012) 546-550 | extract only | https://doi.org/10.1007/s11837-012-0329-x |
| Copper content of slag in a PS converter, Molten Slags 2000, paper 169 | extract only | https://www.pyro.co.za/MoltenSlags2000/pdfs/169.pdf |
| Schlesinger, Davenport et al., Extractive Metallurgy of Copper, ch. 8-9 | extract only | https://www.sciencedirect.com/book/monograph/9780128218754/extractive-metallurgy-of-copper |
| Bustos, Brimacombe and Richards, Can. Metall. Q. 27 (1988) 7-21, read through a secondary extract | extract only | https://doi.org/10.1179/cmq.1988.27.1.7 |
| Aguilera et al., Int. J. Mod. Nonlinear Theory Appl., 2014 | extract only | https://file.scirp.org/Html/6-2340157_52821.htm |
| Fayalite slag viscosity, Metall. Mater. Trans. B, 2025 | extract only | https://doi.org/10.1007/s11663-025-03828-w |
