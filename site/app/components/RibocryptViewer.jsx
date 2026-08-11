import { useState, useRef, useEffect } from "react";
import { select } from "d3-selection";
import { axisBottom, axisLeft } from "d3-axis";
import { scaleLinear } from "d3-scale";
import { zoom } from "d3-zoom";
import { area } from "d3-shape";
import { HeaderWithModal } from "../utils.jsx";
import { useRibocrypt, useRibocryptDetails } from "../hooks.js";

const margin = {top: 20, right: 30, bottom: 40, left: 55};
const width = 1000 - margin.left - margin.right;
const height = 260 - margin.top - margin.bottom;

// Ribo-seq footprint (RFP) coverage plot. Renders the per-nucleotide coverage
// array as a green area chart. The x-axis (transcript position) can be zoomed
// (mouse wheel) and panned (click + drag); the y-axis shows RFP coverage.
const RibocryptCoveragePlot = ({coverage}) => {
    const svgRef = useRef();
    const [currentZoomState, setCurrentZoomState] = useState();

    useEffect(() => {
        if (!svgRef.current || !Array.isArray(coverage) || coverage.length === 0) {
            return;
        }

        // Coverage values can contain NaN (positions with no data): treat as 0.
        const values = coverage.map(v => (Number.isFinite(v) ? v : 0));
        const maxValue = Math.max(1, ...values);

        const svg = select(svgRef.current);

        const xScale = scaleLinear()
            .domain([0, values.length - 1])
            .range([margin.left, margin.left + width]);

        if (currentZoomState) {
            const newXScale = currentZoomState.rescaleX(xScale);
            xScale.domain(newXScale.domain());
        }

        const yScale = scaleLinear()
            .domain([0, maxValue])
            .range([margin.top + height, margin.top]);

        const xAxis = axisBottom(xScale);
        const yAxis = axisLeft(yScale);
        svg.select(".x-axis")
            .style("transform", `translateY(${margin.top + height}px)`)
            .call(xAxis);
        svg.select(".y-axis")
            .style("transform", `translateX(${margin.left}px)`)
            .call(yAxis);

        const areaGenerator = area()
            .x((d, i) => xScale(i))
            .y0(yScale(0))
            .y1(d => yScale(d));

        svg.select(".coverage-area")
            .datum(values)
            .attr("fill", "#16a34a")
            .attr("fill-opacity", 0.35)
            .attr("stroke", "#15803d")
            .attr("stroke-width", 1)
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("d", areaGenerator);

        svg.selectAll(".y-axis-label")
            .data(["RFP"])
            .join("text")
            .attr("class", "y-axis-label")
            .attr("text-anchor", "middle")
            .attr("fill", "#334155")
            .style("font-size", "12px")
            .attr("x", -(margin.top + height / 2))
            .attr("y", 14)
            .attr("transform", "rotate(-90)")
            .text(d => d);

        const zoomBehavior = zoom()
            .scaleExtent([1, 50])
            .translateExtent([[margin.left, 0], [margin.left + width, height]])
            .extent([[margin.left, 0], [margin.left + width, height]])
            .on("zoom", event => setCurrentZoomState(event.transform));

        svg.call(zoomBehavior);
    }, [coverage, currentZoomState]);

    return (
        <svg
            ref={svgRef}
            className="mt-4 w-full"
            viewBox={`0 0 ${width + margin.left + margin.right} ${height + margin.top + margin.bottom}`}
        >
            <defs>
                <clipPath id="ribocrypt-clip">
                    <rect x={margin.left} y={margin.top} width={width} height={height} />
                </clipPath>
            </defs>
            <path className="coverage-area" />
            <g className="x-axis" />
            <g className="y-axis" />
        </svg>
    );
};

// Ribocrypt viewer.
// Consumes /proteins/:id/ribocrypt (see routes.py :: ribocrypt) which returns
// one row per (transcript_translation, transcript) pairing with quality
// scores (PIF, UNI, DROPOFF, Measured_TE, RiboNN_TE). Selecting a row loads
// per-ORF ribo-seq coverage from /proteins/:tt_id/ribocrypt_details (see
// routes.py :: ribocrypt_details) and renders it as a zoomable/pannable RFP
// coverage area chart (RibocryptCoveragePlot), with the score table below.
const RibocryptViewer = ({species_sn, protein_seq_id}) => {
    const {isReady, rows} = useRibocrypt({species_sn, protein_seq_id});

    const [selectedTtId, setSelectedTtId] = useState(null);

    useEffect(() => {
        if (isReady && rows.length > 0 && selectedTtId === null) {
            setSelectedTtId(rows[0].tt_id);
        }
    }, [isReady, rows, selectedTtId]);

    const {isReady: detailsReady, coverage} = useRibocryptDetails({
        species_sn,
        transcript_translation_id: selectedTtId
    });

    return (
        <div className="shadow-[0px_0px_6px_0px_rgba(0,0,0,0.2)] rounded p-3 mt-3 mr-3">
            <div className="border-b width-full border-slate-200">
                <HeaderWithModal title="Ribocrypt">
                    <p>Ribocrypt quality scores and translation efficiency metrics for each ORF on this protein's transcripts.</p>
                </HeaderWithModal>
            </div>

            {!isReady ? (
                <div className="mt-4 text-sm text-slate-500">Loading…</div>
            ) : rows.length === 0 ? (
                <div className="mt-4 flex h-64 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                    <div className="text-sm">No Ribocrypt data available for this protein.</div>
                </div>
            ) : (
                <>
                    {selectedTtId === null ? (
                        <div className="mt-4 flex h-48 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                            <div className="text-sm">Select a transcript below to load its RFP coverage.</div>
                        </div>
                    ) : !detailsReady ? (
                        <div className="mt-4 flex h-48 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                            <div className="text-sm">Loading coverage for tt_id {selectedTtId}…</div>
                        </div>
                    ) : coverage === null || coverage.length === 0 ? (
                        <div className="mt-4 flex h-48 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                            <div className="text-sm">No coverage data available for tt_id {selectedTtId}.</div>
                        </div>
                    ) : (
                        <div>
                            <RibocryptCoveragePlot key={selectedTtId} coverage={coverage} />
                        </div>
                    )}

                    <div className="mt-4 overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="border-b border-slate-200 text-left text-slate-500">
                                    <th className="py-1 pr-3 font-medium">Transcript</th>
                                    <th className="py-1 pr-3 font-medium">Quality</th>
                                    <th className="py-1 pr-3 font-medium">PIF</th>
                                    <th className="py-1 pr-3 font-medium">UNI</th>
                                    <th className="py-1 pr-3 font-medium">DROPOFF</th>
                                    <th className="py-1 pr-3 font-medium">Measured TE</th>
                                    <th className="py-1 pr-3 font-medium">RiboNN TE</th>
                                </tr>
                            </thead>
                            <tbody>
                                {rows.map((r, i) => (
                                    <tr
                                        key={`${r.tt_id}-${r.transcript_id}-${i}`}
                                        onClick={() => setSelectedTtId(r.tt_id)}
                                        className={`cursor-pointer border-b border-slate-100 last:border-0 hover:bg-slate-50 ${selectedTtId === r.tt_id ? 'bg-slate-100' : ''}`}
                                    >
                                        <td className="py-1 pr-3 font-mono">{r.trans_accession}</td>
                                        <td className="py-1 pr-3">{r.quality_score}</td>
                                        <td className="py-1 pr-3">{formatNum(r.PIF)}</td>
                                        <td className="py-1 pr-3">{formatNum(r.UNI)}</td>
                                        <td className="py-1 pr-3">{formatNum(r.DROPOFF)}</td>
                                        <td className="py-1 pr-3">{formatNum(r.Measured_TE)}</td>
                                        <td className="py-1 pr-3">{formatNum(r.RiboNN_TE)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </>
            )}
        </div>
    );
};

const formatNum = v => {
    if (v === null || v === undefined || v === '') return '—';
    const n = Number(v);
    return Number.isFinite(n) ? n.toFixed(3) : String(v);
};

export default RibocryptViewer;
