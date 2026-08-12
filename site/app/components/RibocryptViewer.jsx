import { useState, useRef, useEffect } from "react";
import { select } from "d3-selection";
import { axisBottom, axisLeft } from "d3-axis";
import { scaleLinear } from "d3-scale";
import { zoom } from "d3-zoom";
import { line, area } from "d3-shape";
import { HeaderWithModal } from "../utils.jsx";
import { useRibocrypt, useRibocryptDetails } from "../hooks.js";

const margin = {top: 20, right: 30, bottom: 40, left: 55};
const width = 1000 - margin.left - margin.right;
const plotHeight = 160;
const xAxisY = margin.top + plotHeight;
const transcriptY = xAxisY + 62;   // transcript backbone / exon boxes
const orfY = transcriptY + 18;     // ORF row, sitting below the transcript
const exonHeight = 7;
const orfHeight = 9;
const frameTrackTop = orfY + 16;   // top of the three-frame codon track
const frameBandHeight = 10;        // height of each of the three frame bands
const frameBandGap = 1;            // vertical gap between frame bands
const frameTrackHeight = 3 * frameBandHeight + 2 * frameBandGap;
const totalHeight = frameTrackTop + frameTrackHeight + 10;

// Reading-frame colors: frame 0 green, frame 1 red, frame 2 blue.
const FRAME_COLORS = ["#16a34a", "#dc2626", "#2563eb"];
const START_CODONS = new Set(["ATG"]);
const STOP_CODONS = new Set(["TAA", "TAG", "TGA"]);

// Parse a segments column ("[[start,end],...]" genomic coordinates) into an
// array of [start, end] pairs. Returns null when unavailable/invalid.
const parseSegments = s => {
    if (!s) return null;
    try {
        const parsed = typeof s === "string" ? JSON.parse(s) : s;
        return Array.isArray(parsed) && parsed.length > 0 ? parsed : null;
    } catch {
        return null;
    }
};

// Map a genomic coordinate to a transcript (spliced) coordinate, mirroring how
// the ribocrypt_details coverage array is built server-side: exons are walked
// in list order and, on the minus strand, each exon is read 3'→5'.
const genomicToTranscript = (g, exons, strand) => {
    let offset = 0;
    for (const [s, e] of exons) {
        const len = e - s;
        if (g >= s && g <= e) {
            return strand === "-" ? offset + (e - g) : offset + (g - s);
        }
        offset += len;
    }
    return null;
};

// Ribo-seq footprint (RFP) coverage plot with a transcript/ORF track below.
// The coverage is split into the three reading frames (relative to the ORF
// start) and drawn as three curves: frame 0 green, frame 1 red, frame 2 blue,
// all in transcript coordinates. The track below shows the transcript exons
// (slate boxes) with the displayed ORF (green box) on a separate row, sharing
// the same zoomable/pannable x-axis.
const RibocryptCoveragePlot = ({coverage, transcriptSegments, protSegments, strand, transcriptLabel, orfLabel, transcriptSequence}) => {
    const svgRef = useRef();
    const [currentZoomState, setCurrentZoomState] = useState();

    useEffect(() => {
        if (!svgRef.current || !Array.isArray(coverage) || coverage.length === 0) {
            return;
        }

        // Coverage values can contain NaN (positions with no data): treat as 0.
        const values = coverage.map(v => (Number.isFinite(v) ? v : 0));
        const maxValue = Math.max(1, ...values);

        // Transcript exons -> cumulative spans in transcript coordinates.
        const exons = parseSegments(transcriptSegments);
        const orfSegs = parseSegments(protSegments);

        let exonSpans = [];
        let transcriptLen = values.length;
        if (exons) {
            let offset = 0;
            exonSpans = exons.map(([s, e]) => {
                const span = [offset, offset + (e - s)];
                offset += (e - s);
                return span;
            });
            transcriptLen = Math.max(offset, values.length);
        }

        let orfRange = null;
        if (exons && orfSegs) {
            const coords = [];
            for (const [s, e] of orfSegs) {
                const a = genomicToTranscript(s, exons, strand);
                const b = genomicToTranscript(e, exons, strand);
                if (a !== null) coords.push(a);
                if (b !== null) coords.push(b);
            }
            if (coords.length > 0) {
                orfRange = [Math.min(...coords), Math.max(...coords)];
            }
        }

        const svg = select(svgRef.current);

        const xScale = scaleLinear()
            .domain([0, Math.max(values.length - 1, transcriptLen)])
            .range([margin.left, margin.left + width]);

        if (currentZoomState) {
            const newXScale = currentZoomState.rescaleX(xScale);
            xScale.domain(newXScale.domain());
        }

        const yScale = scaleLinear()
            .domain([0, maxValue])
            .range([xAxisY, margin.top]);

        const xAxis = axisBottom(xScale);
        const yAxis = axisLeft(yScale);
        svg.select(".x-axis")
            .style("transform", `translateY(${xAxisY}px)`)
            .call(xAxis);
        svg.select(".y-axis")
            .style("transform", `translateX(${margin.left}px)`)
            .call(yAxis);

        // Split the signal into the three reading frames. The frame is defined
        // relative to the ORF start (transcript coord) when known, so frame 0
        // aligns with the ORF's codon first positions.
        const frameOrigin = orfRange ? orfRange[0] : 0;
        const frameOf = i => (((i - frameOrigin) % 3) + 3) % 3;
        const framePoints = [[], [], []];
        values.forEach((v, i) => framePoints[frameOf(i)].push({i, v}));

        const lineGenerator = line()
            .x(d => xScale(d.i))
            .y(d => yScale(d.v));

        const areaGenerator = area()
            .x(d => xScale(d.i))
            .y0(yScale(0))
            .y1(d => yScale(d.v));

        svg.selectAll(".frame-area")
            .data(framePoints)
            .join("path")
            .attr("class", "frame-area")
            .attr("fill", (d, i) => FRAME_COLORS[i])
            .attr("fill-opacity", 0.2)
            .attr("stroke", "none")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("d", d => areaGenerator(d));

        svg.selectAll(".frame-curve")
            .data(framePoints)
            .join("path")
            .attr("class", "frame-curve")
            .attr("fill", "none")
            .attr("stroke", (d, i) => FRAME_COLORS[i])
            .attr("stroke-width", 1)
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("d", d => lineGenerator(d));

        svg.selectAll(".y-axis-label")
            .data(["RFP"])
            .join("text")
            .attr("class", "y-axis-label")
            .attr("text-anchor", "middle")
            .attr("fill", "#334155")
            .style("font-size", "12px")
            .attr("x", -(margin.top + plotHeight / 2))
            .attr("y", 14)
            .attr("transform", "rotate(-90)")
            .text(d => d);

        svg.selectAll(".x-axis-label")
            .data(["Transcript position (nt)"])
            .join("text")
            .attr("class", "x-axis-label")
            .attr("text-anchor", "middle")
            .attr("fill", "#334155")
            .style("font-size", "12px")
            .attr("x", margin.left + width / 2)
            .attr("y", xAxisY + 36)
            .text(d => d);

        // ---- Transcript / ORF track ----------------------------------------
        // Backbone line spanning the full transcript.
        svg.selectAll(".transcript-backbone")
            .data(exonSpans.length > 0 ? [[0, transcriptLen]] : [])
            .join("line")
            .attr("class", "transcript-backbone")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("x1", d => xScale(d[0]))
            .attr("x2", d => xScale(d[1]))
            .attr("y1", transcriptY)
            .attr("y2", transcriptY)
            .attr("stroke", "#94a3b8")
            .attr("stroke-width", 1);

        svg.selectAll(".exon-box")
            .data(exonSpans)
            .join("rect")
            .attr("class", "exon-box")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("x", d => xScale(d[0]))
            .attr("width", d => Math.max(1, xScale(d[1]) - xScale(d[0])))
            .attr("y", transcriptY - exonHeight / 2)
            .attr("height", exonHeight)
            .attr("fill", "#64748b");

        svg.selectAll(".orf-box")
            .data(orfRange ? [orfRange] : [])
            .join("rect")
            .attr("class", "orf-box")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("x", d => xScale(d[0]))
            .attr("width", d => Math.max(1, xScale(d[1]) - xScale(d[0])))
            .attr("y", orfY - orfHeight / 2)
            .attr("height", orfHeight)
            .attr("fill", "#16a34a")
            .attr("fill-opacity", 0.85);

        // Protein accession of the displayed ORF, placed just after the ORF box.
        svg.selectAll(".orf-label")
            .data(orfRange && orfLabel ? [orfRange] : [])
            .join("text")
            .attr("class", "orf-label")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("fill", "#166534")
            .style("font-size", "11px")
            .attr("x", d => xScale(d[1]) + 4)
            .attr("y", orfY + 3)
            .text(orfLabel);

        svg.selectAll(".track-label")
            .data(exonSpans.length > 0 && transcriptLabel ? [transcriptLabel] : [])
            .join("text")
            .attr("class", "track-label")
            .attr("fill", "#334155")
            .style("font-size", "11px")
            .attr("x", margin.left)
            .attr("y", transcriptY - exonHeight / 2 - 8)
            .text(d => d);

        // ---- Three-frame codon track ---------------------------------------
        // Three stacked bands, one per reading frame (relative to the ORF start
        // so band 0 = the ORF's own frame). Each band is filled with its frame
        // color; within it, start codons (ATG) are drawn as white vertical
        // lines and stop codons (TAA/TAG/TGA) as black vertical lines. Codon
        // positions are read from the transcript nucleotide sequence, which
        // shares the transcript-coordinate x-axis with the coverage.
        const seq = typeof transcriptSequence === "string" ? transcriptSequence.toUpperCase() : null;
        const bandTop = b => frameTrackTop + b * (frameBandHeight + frameBandGap);

        const frameBands = seq ? [0, 1, 2] : [];
        svg.selectAll(".frame-band")
            .data(frameBands)
            .join("rect")
            .attr("class", "frame-band")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("x", xScale(0))
            .attr("width", Math.max(1, xScale(Math.max(seq ? seq.length : 0, transcriptLen)) - xScale(0)))
            .attr("y", b => bandTop(b))
            .attr("height", frameBandHeight)
            .attr("fill", b => FRAME_COLORS[b])
            .attr("fill-opacity", 0.55);

        // Collect codon marks for all three bands.
        const codonMarks = [];
        if (seq) {
            for (let b = 0; b < 3; b++) {
                const start = ((frameOrigin + b) % 3 + 3) % 3;
                for (let p = start; p + 3 <= seq.length; p += 3) {
                    const codon = seq.slice(p, p + 3);
                    if (START_CODONS.has(codon)) {
                        codonMarks.push({p, band: b, type: "start"});
                    } else if (STOP_CODONS.has(codon)) {
                        codonMarks.push({p, band: b, type: "stop"});
                    }
                }
            }
        }

        svg.selectAll(".codon-mark")
            .data(codonMarks)
            .join("line")
            .attr("class", "codon-mark")
            .attr("clip-path", "url(#ribocrypt-clip)")
            .attr("x1", d => xScale(d.p))
            .attr("x2", d => xScale(d.p))
            .attr("y1", d => bandTop(d.band))
            .attr("y2", d => bandTop(d.band) + frameBandHeight)
            .attr("stroke", d => (d.type === "start" ? "#ffffff" : "#000000"))
            .attr("stroke-width", 1);

        // Left-hand label for the frame track.
        svg.selectAll(".frame-track-label")
            .data(seq ? ["Frames"] : [])
            .join("text")
            .attr("class", "frame-track-label")
            .attr("fill", "#334155")
            .style("font-size", "11px")
            .attr("x", margin.left)
            .attr("y", frameTrackTop - 4)
            .text(d => d);

        const zoomBehavior = zoom()
            .scaleExtent([1, 50])
            .translateExtent([[margin.left, 0], [margin.left + width, plotHeight]])
            .extent([[margin.left, 0], [margin.left + width, plotHeight]])
            .on("zoom", event => setCurrentZoomState(event.transform));

        svg.call(zoomBehavior);
    }, [coverage, transcriptSegments, protSegments, strand, transcriptLabel, orfLabel, transcriptSequence, currentZoomState]);

    return (
        <svg
            ref={svgRef}
            className="mt-4 w-full"
            viewBox={`0 0 ${width + margin.left + margin.right} ${totalHeight}`}
        >
            <defs>
                <clipPath id="ribocrypt-clip">
                    <rect x={margin.left} y={0} width={width} height={totalHeight} />
                </clipPath>
            </defs>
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
// routes.py :: ribocrypt_details) — { coverage, transcript_segments,
// prot_segments, transcript_sequence } — and renders it as a zoomable/pannable
// RFP coverage area chart with a transcript/ORF track and a three-frame codon
// track below (RibocryptCoveragePlot), plus the score table.
const RibocryptViewer = ({species_sn, protein_seq_id}) => {
    const {isReady, rows} = useRibocrypt({species_sn, protein_seq_id});

    const [selectedTtId, setSelectedTtId] = useState(null);

    useEffect(() => {
        if (isReady && rows.length > 0 && selectedTtId === null) {
            setSelectedTtId(rows[0].tt_id);
        }
    }, [isReady, rows, selectedTtId]);

    const {isReady: detailsReady, coverage, transcriptSegments, protSegments, transcriptSequence} = useRibocryptDetails({
        species_sn,
        transcript_translation_id: selectedTtId
    });

    const selectedRow = rows.find(r => r.tt_id === selectedTtId);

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
                            <RibocryptCoveragePlot
                                key={selectedTtId}
                                coverage={coverage}
                                transcriptSegments={transcriptSegments}
                                protSegments={protSegments}
                                strand={selectedRow ? selectedRow.strand : null}
                                transcriptLabel={selectedRow ? selectedRow.trans_accession : null}
                                orfLabel={selectedRow ? selectedRow.prot_acc : null}
                                transcriptSequence={transcriptSequence}
                            />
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
