import { useState, useReducer, useRef, useEffect } from "react"
import { select } from 'd3-selection'
import { axisBottom, axisLeft } from 'd3-axis'
import { scaleLinear } from 'd3-scale'
import { zoom } from 'd3-zoom'
import { useFetchProtPsms, useFetchPsm, useMsCoverage } from '../hooks.js'
import Select from "../widgets/Select.jsx";
import { downloadFile, decoratedlist, horizontalList, HeaderWithModal } from "../utils.jsx"

const margin = {top: 50, right: 30, bottom: 75, left: 40}
const width = 1000 - margin.left - margin.right
const height = 300 - margin.top - margin.bottom
const ppmTrackHeight = 45
const ppmTrackTop = height + 30
const experimentNameMaxLength = 28

const sanitizeSpectrumTitle = (title) =>
  `${title,split('scan=').slice(-1)[0]}`

const SpectrumViewer = ({species_sn, protein_seq_id}) => {
    const [activeSearchTab, setActiveSearchTab] = useState("closed");
    const {isReady: coverageisReady, coverage} = useMsCoverage({species_sn, protein_seq_id})

    const {isReady, prot_psms} = useFetchProtPsms({species_sn, protein_seq_id})

    const pmsStateReducer = (state, action) => {
      const { type, payload } = action;
      switch (type) {
        case 'init':{
          return {
            selected_psm: {
              study_id: "",
              sequence: "",
              scan_number: "",
              psm_id: -1
            },
            psms: [],
            spectrum: {},
            spectrum_annotation: {},
            studies: [],
            filteredPeptides: [],
            filteredSpectra: [],
          }
        }
        case 'load_psms':{
          if (payload.length <1) {
            return {...state}
          }
          const best_psm = payload.reduce((prev, current) => (prev.psm_score > current.psm_score) ? prev : current)
          const studyPsms = payload.filter((c) => c.study_id === best_psm.study_id)
          const filteredPeptides = Array.from(new Set(studyPsms.map(item => item.sequence)))
          return {
            ...state,
            psms: payload,
            studies: Array.from(new Set(payload.map((item) => item.study_id))),
            filteredPeptides: filteredPeptides,
            filteredSpectra: Array.from(new Set(studyPsms.filter((c) => c.sequence === best_psm.sequence).map(item => item.scan_number))),
            selected_psm: best_psm,
          };
        }
        case 'select_study': {
          const studyPsms = state.psms.filter((c) => c.study_id === payload.value)
          const selected_psm = studyPsms.reduce((prev, current) => (prev.psm_score > current.psm_score) ? prev : current)
          const filteredPeptides = Array.from(new Set(studyPsms.map(item => item.sequence)))
          const filteredSpectra = Array.from(new Set(studyPsms.filter((c) => c.sequence === selected_psm.sequence).map(item => item.scan_number)))
          return {
            ...state,
            filteredPeptides: filteredPeptides,
            filteredSpectra: filteredSpectra,
            selected_psm: selected_psm,
          };
        }
        case 'select_peptide': {
          const filteredPsms = state.psms.filter((c) => c.study_id === state.selected_psm.study_id && c.sequence === payload.value)
          const filteredSpectra = Array.from(new Set(filteredPsms.map(item => item.scan_number)))
          const selected_psm = filteredPsms.reduce((prev, current) => (prev.psm_score > current.psm_score) ? prev : current)
          return {
            ...state,
            filteredSpectra: filteredSpectra,
            selected_psm: selected_psm,
          };
        }
        case 'select_spectrum': {
          const matches = state.psms.filter((c) => c.study_id === state.selected_psm.study_id && c.sequence === state.selected_psm.sequence && c.scan_number === payload.value)
          if (matches.length < 1) {
            return { ...state }
          }
          const selected_psm = matches.reduce((prev, current) => (prev.psm_score > current.psm_score) ? prev : current)
          return {
            ...state,
            selected_psm: selected_psm,
          };
        }
        default:
          return { ...state };
      }
    };

    const [psmStateView, dispatchPsmStates] = useReducer(pmsStateReducer, pmsStateReducer(null, {type:'init', payload:null}));

    useEffect(() => {dispatchPsmStates({type: 'load_psms', payload: prot_psms})}, [isReady]);

    const {isReady:psmIsReady, psm, fetchPsm} = useFetchPsm()

    useEffect(() => {
      if (psmStateView.selected_psm.psm_id !== -1) {
        
        fetchPsm(species_sn, psmStateView.selected_psm.psm_id)
      }
    }, [psmStateView.selected_psm.psm_id])

    const [currentZoomState, setCurrentZoomState] = useState();
    const svgRef = useRef();

    useEffect(() => {
      if (!psmIsReady || activeSearchTab !== "closed" || !svgRef.current){
        return;
      }
      const spectrum = psm.spectrum
      const spectrum_annotation = psm.spec_ann

      const svg = select(svgRef.current);
      const xScale = scaleLinear().domain(
          [Math.min(...spectrum["m/z"]), Math.max(...spectrum["m/z"])]
        ).range([margin.left, width]);

      if (currentZoomState) {
        const newXScale = currentZoomState.rescaleX(xScale);
        xScale.domain(newXScale.domain());
      }

      const yScale = scaleLinear().domain([0, 1]).range([height, margin.top]);

      const xAxis = axisBottom(xScale);
      const yAxis = axisLeft(yScale);
      svg.select(".x-axis").style("transform", "translateY("+height+"px)").call(xAxis);
      svg.select(".y-axis").style("transform", "translateX("+margin.left+"px)").call(yAxis);

      function getRelInt(intensity) {
        return (intensity / Math.max(...spectrum.intensity));
      }

      function getPeaksD(mz, intensity) {
        return (`M${xScale(mz)},${yScale(0)}L${xScale(mz)},${yScale(getRelInt(intensity))}`);
      }

      function getPeakColor(data) {
        switch (data.Subtype) {
          case "y":
            return ("red");
          case "b":
            return ("blue");
        }
      }

      function getPpmError(data) {
        return (data["m/z Error (Da)"] / data["Theoretic m/z"]) * 1000000;
      }

      const ppmErrors = spectrum_annotation.peak_anns
        .map(getPpmError)
        .filter(Number.isFinite);
      const maxAbsPpmError = ppmErrors.length > 0 ? Math.max(...ppmErrors.map(Math.abs)) : 0;
      const ppmLimit = Math.max(5, Math.ceil(maxAbsPpmError));
      const ppmScale = scaleLinear()
        .domain([-ppmLimit, ppmLimit])
        .range([ppmTrackTop + ppmTrackHeight, ppmTrackTop]);
      const ppmTickValues = ppmScale.ticks(5);

      svg
        .selectAll(".peak-bg")
        .data(spectrum["m/z"])
        .join("path")
        .attr("class", "peak-bg")
        .attr("d", (value, idx) => getPeaksD(value, spectrum.intensity[idx]))
        .attr("fill", "none")
        .attr("stroke", "grey");
        
      svg
        .selectAll(".tooltip-ion-name")
        .data(spectrum_annotation.peak_anns)
        .join("text")
        .attr("class", "tooltip-ion-name")
        .text(value => value.Name)
        .attr("text-anchor", "middle")
        .style("fill", value => getPeakColor(value))
        .attr("x", value => xScale(value["m/z"]))
        .attr("y", value => yScale(getRelInt(value.Intensity)) - 8)
        .on("mouseenter", value => {
          svg
            .selectAll(".tooltip-bg")
            .data([value])
            .join("rect")
            .attr("class", "tooltip-bg")
            .attr("width", 150)
            .attr("height", 50)
            .attr("fill", "white")
            .attr("x", xScale(value.srcElement.__data__["m/z"]) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) - 38);
          svg
            .selectAll(".tooltip-charge")
            .data([value])
            .join("text")
            .attr("class", "tooltip-charge")
            .text(`charge: ${value.srcElement.__data__["Fragment Charge"]}+`)
            .attr("x", xScale(value.srcElement.__data__["m/z"]) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) - 24);
          svg
            .selectAll(".tooltip-mz")
            .data([value])
            .join("text")
            .attr("class", "tooltip-mz")
            .text(`m/z: ${value.srcElement.__data__["m/z"]}`)
            .attr("x", xScale(value.srcElement.__data__["m/z"]) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) - 8);
          svg
            .selectAll(".tooltip-abundance")
            .data([value])
            .join("text")
            .attr("class", "tooltip-abundance")
            .text(`rel. abundance: ${Math.round(getRelInt(value.srcElement.__data__.Intensity) * 100)/100}`)
            .attr("x", xScale(value.srcElement.__data__["m/z"]) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) + 8);
        })
        .on("mouseleave", () => {
          svg.select(".tooltip-charge").remove();
          svg.select(".tooltip-mz").remove();
          svg.select(".tooltip-abundance").remove();
          svg.select(".tooltip-bg").remove();
        });

      svg
        .selectAll(".peak-ann")
        .data(spectrum_annotation.peak_anns)
        .join("path")
        .attr("class", "peak-ann")
        .attr("d", value => getPeaksD(value["m/z"], value.Intensity))
        .attr("fill", "none")
        .attr("stroke-width", 2)
        .attr("stroke", value => getPeakColor(value))
        .on("mouseenter", value => {
          svg
            .selectAll(".tooltip-charge")
            .data([value])
            .join("text")
            .attr("class", "tooltip-charge")
            .text(`charge: ${value.srcElement.__data__["Fragment Charge"]}+`)
            .attr("x", xScale(value.srcElement.__data__.mz) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) - 24);
          svg
            .selectAll(".tooltip-mz")
            .data([value])
            .join("text")
            .attr("class", "tooltip-mz")
            .text(`m/z: ${value.srcElement.__data__.mz}`)
            .attr("x", xScale(value.srcElement.__data__.mz) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) - 8);
          svg
            .selectAll(".tooltip-abundance")
            .data([value])
            .join("text")
            .attr("class", "tooltip-abundance")
            .text(`rel. abundance: ${Math.round(getRelInt(value.srcElement.__data__.Intensity) * 100)/100}`)
            .attr("x", xScale(value.srcElement.__data__.mz) + 18)
            .attr("y", yScale(getRelInt(value.srcElement.__data__.Intensity)) + 8);
        })
        .on("mouseleave", () => {
          svg.select(".tooltip-charge").remove();
          svg.select(".tooltip-mz").remove();
          svg.select(".tooltip-abundance").remove();
        });

      svg
        .selectAll(".ppm-zero-line")
        .data([0])
        .join("line")
        .attr("class", "ppm-zero-line")
        .attr("x1", margin.left)
        .attr("x2", width)
        .attr("y1", ppmScale(0))
        .attr("y2", ppmScale(0))
        .attr("stroke", "#9ca3af")
        .attr("stroke-dasharray", "3 3");

      svg
        .selectAll(".ppm-axis")
        .data([0])
        .join("g")
        .attr("class", "ppm-axis")
        .style("transform", `translateX(${margin.left}px)`)
        .call(axisLeft(ppmScale).tickValues(ppmTickValues));

      svg
        .selectAll(".ppm-error-dot")
        .data(spectrum_annotation.peak_anns)
        .join("circle")
        .attr("class", "ppm-error-dot")
        .attr("cx", value => xScale(value["m/z"]))
        .attr("cy", value => ppmScale(getPpmError(value)))
        .attr("r", 3)
        .attr("fill", value => getPeakColor(value))
        .attr("stroke", "white")
        .attr("stroke-width", 1)
        .on("mouseenter", value => {
          svg
            .selectAll(".tooltip-ppm")
            .data([value])
            .join("text")
            .attr("class", "tooltip-ppm")
            .text(`error: ${getPpmError(value.srcElement.__data__).toFixed(2)} ppm`)
            .attr("x", xScale(value.srcElement.__data__["m/z"]) + 8)
            .attr("y", ppmScale(getPpmError(value.srcElement.__data__)) - 8);
        })
        .on("mouseleave", () => {
          svg.select(".tooltip-ppm").remove();
        });

      svg
        .selectAll('.x-axis-label')
        .data(['m/z'])
        .join('text')
        .attr('class', 'x-axis-label')
        .attr('x', width/2)
        .attr('y', height + 24)
        .text(v => v)
      svg
        .selectAll('.ppm-axis-label')
        .data(['error (ppm)'])
        .join('text')
        .attr('class', 'ppm-axis-label')
        .attr('x', -ppmScale(0))
        .attr('y', 8)
        .attr('transform', 'rotate(-90)')
        .attr('text-anchor', 'middle')
        .text(v => v)
      svg
        .selectAll('.y-axis-label')
        .data(['rel. intensity'])
        .join('text')
        .attr('class', 'y-axis-label')
        .attr('x', 10)
        .attr('y', height/2 + 60 )
        .text(v => v)
        .attr('transform', `rotate(-90,10,${height/2 + 60})`)
        

      const peptide_position = {
        "x":width - (spectrum_annotation.Sequence.length * 18), 
        "y":12
      };

      svg
        .selectAll(".peptide-frag")
        .data(spectrum_annotation.Sequence)
        .join("text")
        .attr("class", "peptide-frag")
        .attr("fill", "black")
        .attr("x", (value, index) => peptide_position.x + index * 18)
        .attr("y", peptide_position.y)
        .attr("text-anchor", "middle")
        .attr("font-family", "Courier")
        .style("font-size", 16)
        .text(value => value);
      
      function getSeparator(p_ann) {
        switch (p_ann.Subtype) {
          case 'b':// top blue
            var i = p_ann.Number -1
            return (`M${peptide_position.x + 3 + 18*i},${0}L${peptide_position.x + 9 + 18*i},${3}L${peptide_position.x + 9 + 18*i},${10}`);

          case 'y':// bottom red
            var i = spectrum_annotation.Sequence.length - p_ann.Number -1
            return (`M${peptide_position.x + 9 + 18*i},${10}L${peptide_position.x + 9 + 18*i},${18}L${peptide_position.x + 15 + 18*i},${21}`);
        }
      }

      const yb = /y|b/;

      svg
        .selectAll(".frag-sep")
        .data(spectrum_annotation.peak_anns.filter(p => yb.test(p.Name)))
        .join("path")
        .attr("class", "frag-sep")
        .attr("d", value => getSeparator(value)) 
        .attr("fill", "none")
        .attr("stroke", value => getPeakColor(value));
      
      const zoomBehavior = zoom()
        .scaleExtent([1, 5])
        .translateExtent([[0,0], [width, height]])
        .on("zoom", (event) => {
          const zoomState = event.transform;
          setCurrentZoomState(zoomState);
        });
      
      zoomBehavior(svg);

    }, [activeSearchTab, currentZoomState, prot_psms, psm]);

    const downloadPsms = e => {
      
      e.preventDefault()

      let headers = ["psm_id,sequence,experiment_id,study_id,scan_number,psm_score"]
      downloadFile({
        data: [...headers, ...prot_psms.map(r => Object.values(r).join(','))].join('\n'),
        fileName: `PSMs_${protein_seq_id}.csv`,
        fileType: 'text/csv',
      })
    }

    const downloadMgf = e => {
      e.preventDefault()

      let headers = [
        'BEGIN IONS',
        `TITLE=${psm.spectrum.TITLE}`,
        `RTINSECONDS=${psm.spectrum.RTINSECONDS}`,
        `PEPMASS=${psm.spectrum.PEPMASS}`,
        `CHARGE=${psm.spectrum.CHARGE}`]

      downloadFile({
        data: [...headers, ...psm.spectrum['m/z'].map((mz, idx) => `${mz},${psm.spectrum['intensity'][idx]}`), 'END IONS'].join('\n'),
        fileName: `spectrum_${protein_seq_id}_${psm.spectrum.TITLE}.mgf`,
        fileType: 'text',
      })
    }

    if (!isReady | !psmIsReady) {
      return <span>Loading</span>
    };

    return (
      <div className="shadow-[0px_0px_6px_0px_rgba(0,0,0,0.2)] rounded p-3 mt-3 mr-3">
        <div className="border-b width-full border-slate-200">
          <HeaderWithModal title="Mass Spectrometry">
            <p>Browse peptide spectrum matches (PSMs) resulting from the re-analyses of public mass spectrometry data using the OpenProt protein library.
            <a className="cursor-pointer hover:underline text-blue-600" href='/documentation'> See the documentation</a> for more details on the method.</p>
            <p>Select a study name, a peptide and a specific spectrum to see it on the spectrum viewer. The viewer can zoom (by rolling the mouse wheel) and pan (by clicking and dragging).</p>
          </HeaderWithModal>
          <div className="mt-3 flex gap-2">
            <SearchTabButton
              isActive={activeSearchTab === "closed"}
              onClick={() => setActiveSearchTab("closed")}
            >
              Closed search
            </SearchTabButton>
            <SearchTabButton
              isActive={activeSearchTab === "dmo"}
              onClick={() => setActiveSearchTab("dmo")}
            >
              DMO search
            </SearchTabButton>
          </div>
        </div>

        {activeSearchTab === "closed" ? (
          <>
            <div className="flex">
              {horizontalList('studies', coverage.n_studies, null, "number of independent studies" )}
              {horizontalList('unique peptides', coverage.n_detected_unique_peps, null, "number of detected unique peptides" )}
              {horizontalList('detected coverage', `${(coverage.detected_coverage*100).toFixed(1)}%`, null, "sequence coverage from detected peptides following peptide assignation rules" )}
            </div>


            <button className='font-medium text-blue-600 dark:text-blue-500 hover:underline' type='button' onClick={downloadPsms}>download list of PSMs</button>

            <div className="grid grid-cols-5 mb-5 w-full ml-2">

              <div className="">
                  <Selector
              items={psmStateView.studies}
              label={"Study"}
              selectedItem={psmStateView.selected_psm.study_id}
              onChange={e =>
                dispatchPsmStates({
                    type: 'select_study',
                    payload: { value: e},
                  })
                }
              /></div>
              <div className=""><Selector
                  label={"Peptide"}
              items={psmStateView.filteredPeptides}
              selectedItem={psmStateView.selected_psm.sequence}
              onChange={e =>
                dispatchPsmStates({
                    type: 'select_peptide',
                    payload: { value: e},
                  })
                }
              /></div>
              <div className=""><Selector
                  label={"Spectrum"}
              items={psmStateView.filteredSpectra}
              selectedItem={psmStateView.selected_psm.scan_number}
              onChange={e =>
                dispatchPsmStates({
                    type: 'select_spectrum',
                    payload: { value: e },
                  })
                }
              /></div>
              <div className="col-span-2">
                  {decoratedlist('precursor charge', `${psm.spec_ann["Measured Charge"]}+`, null, "measured precursor ion charge")}
                  {decoratedlist('PSM score', psmStateView.selected_psm.psm_score, null, "Percolator score output from Ms2Rescore")}
                  {decoratedlist('PEP', psm.PEP.toExponential(2), null, "posterior error probability")}
                  <ExpandableExperimentName value={psmStateView.selected_psm.experiment_id} />
              </div>
            </div>
              <PsmModificationSummary spectrumAnnotation={psm.spec_ann} />
              <svg ref={svgRef} width={width} height={height + margin.top + margin.bottom}>
                <g className="x-axis" />
                <g className="y-axis" />
              </svg>
           <button className='font-medium text-blue-600 dark:text-blue-500 hover:underline' type='button' onClick={downloadMgf}>download spectrum (mgf)</button>
          </>
        ) : (
          <div className="mt-4 rounded border border-dashed border-slate-300 bg-slate-50 p-6 text-slate-500">
            DMO search spectrum viewer will be available here.
          </div>
        )}
      </div>
    );
}

const SearchTabButton = ({isActive, onClick, children}) => (
    <button
        type="button"
        className={`rounded-t border border-b-0 px-4 py-2 text-sm font-medium ${isActive ? "border-slate-300 bg-white text-slate-900" : "border-transparent bg-slate-100 text-slate-500 hover:bg-slate-200"}`}
        onClick={onClick}
    >
        {children}
    </button>
)

const shortenExperimentName = value => {
    if (!value || value.length <= experimentNameMaxLength) {
        return value;
    }

    const startLength = 14;
    const endLength = 11;
    return `${value.slice(0, startLength)}...${value.slice(-endLength)}`;
}

const ExpandableExperimentName = ({value}) => {
    const [isExpanded, setIsExpanded] = useState(false);
    const shouldShorten = value && value.length > experimentNameMaxLength;
    const displayValue = shouldShorten && !isExpanded ? shortenExperimentName(value) : value;

    return (
        <div className="flex">
            <div className="group relative inline-block m-1 w-1/3 pr-2 text-right border-r-2 border-slate-400 font-bold cursor-default">
                <div>experiment</div>
                <div className="invisible group-hover:visible opacity-0 group-hover:opacity-100 transition bg-blue-400 text-white p-1 rounded absolute bottom-full mb-1 text-xs whitespace-nowrap">
                    name of spectrum file within dataset
                </div>
            </div>
            <div className="m-auto ml-2">
                {shouldShorten ? (
                    <button
                        type="button"
                        className="break-all text-left text-black hover:underline"
                        onClick={() => setIsExpanded(!isExpanded)}
                        aria-expanded={isExpanded}
                    >
                        {displayValue}
                    </button>
                ) : displayValue}
            </div>
        </div>
    );
}

const parseModificationList = value => {
    if (!value || value === "None" || value === "No" || value === "-") {
        return [];
    }

    return value
        .split(/;(?![^()]*\))/)
        .map(item => item.trim())
        .filter(Boolean)
        .map(label => ({label}));
}

const PsmModificationSummary = ({spectrumAnnotation}) => {
    const modifiedSequence = spectrumAnnotation["Modified Sequence"] || spectrumAnnotation.Sequence;
    const fixedMods = parseModificationList(spectrumAnnotation["Fixed Modifications"]);
    const variableMods = parseModificationList(spectrumAnnotation["Variable Modifications"]);
    const modifications = [
        ...fixedMods.map(mod => ({...mod, type: "Fixed"})),
        ...variableMods.map(mod => ({...mod, type: "Variable"})),
    ];

    return (
        <div className="mb-4 rounded border border-slate-200 bg-slate-50 p-3">
            <div className="text-sm text-slate-500">Modified peptide</div>
            <div className="font-mono text-base text-slate-900 break-all">
                {modifiedSequence || "None reported"}
            </div>
            <table className="mt-3 w-full text-sm">
                <thead>
                    <tr className="border-b border-slate-200 text-left text-slate-500">
                        <th className="py-1 pr-3 font-medium">Type</th>
                        <th className="py-1 pr-3 font-medium">Modification</th>
                    </tr>
                </thead>
                <tbody>
                    {modifications.length > 0 ? modifications.map((mod, index) => (
                        <tr key={`${mod.type}-${mod.label}-${index}`} className="border-b border-slate-100 last:border-0">
                            <td className="py-1 pr-3">{mod.type}</td>
                            <td className="py-1 pr-3">{mod.label}</td>
                        </tr>
                    )) : (
                        <tr>
                            <td className="py-1 pr-3 text-slate-500" colSpan="2">
                                No fixed or variable modifications reported
                            </td>
                        </tr>
                    )}
                </tbody>
            </table>
        </div>
    );
}

const Selector = ({label, items, selectedItem, onChange}) =>
    <Select
        label={label}
        onChange={e => onChange(e.target.value)}
        value={selectedItem}
    >
      {
        items.map((item) => (
            <option key={item} value={item}>
                {item}
            </option>
        ))
      }
    </Select>

export default SpectrumViewer
