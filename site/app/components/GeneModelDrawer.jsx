import { useState, useReducer, useRef, useEffect } from "react"
import { select } from 'd3-selection'
import { axisBottom, axisLeft } from 'd3-axis'
import { scaleLinear } from 'd3-scale'
import { zoom } from 'd3-zoom'
import Select from "../widgets/Select.jsx";
import { downloadFile, decoratedlist, horizontalList, HeaderWithModal } from "../utils.jsx"


const GeneModelDrawer = ({transcriptList, highlightedProtein}) => {
   
    const [expanded, setExpanded] = useState(new Set());
    const margin = {top: 50, right: 30, bottom: 20, left: 180}  // Increased left margin for longer transcript accession strings
    const width = 1000 - margin.left - margin.right
    const heightPerTranscript = 40
    const proteinRowHeight = 30; // Height per protein row
    const proteinPadding = 20; // Padding for protein section
    
    // Calculate dynamic total height based on expanded transcripts
    const totalHeight = transcriptList.reduce((height, transcript, i) => {
        let transcriptHeight = heightPerTranscript;
        if (expanded.has(i)) {
            const numProteins = transcript.trxp.length;
            transcriptHeight += proteinPadding + (numProteins * proteinRowHeight);
        }
        return height + transcriptHeight;
    }, 0);
    const svgRef = useRef();
    function reverse(segments, maxVal) {
        return (
            segments.map(pair => pair.map(num => Math.abs(maxVal - num))).map(inner => inner.slice().sort((a, b) => a - b)).sort((a, b) => a[0] - b[0])
        )
    }
    useEffect(() => {
        if (svgRef.current && transcriptList.length > 0) {
            const svg = select(svgRef.current)
            svg.selectAll("*").remove()  // Clear previous drawings
            svg.attr("height", totalHeight + margin.top + margin.bottom)

            // Compute global min and max for shared scale and alignment
            let globalMax = 0;
            let globalMin = Infinity;
            transcriptList.forEach(transcript => {
                const { trxp } = transcript;
                const segments = JSON.parse(trxp.transcript_segments || trxp[0]?.transcript_segments || '[]');
                if (segments.length > 0) {
                    const minValue = Math.min(...segments.flat());
                    const maxValue = Math.max(...segments.flat());
                    if (minValue < globalMin) globalMin = minValue;
                    if (maxValue > globalMax) globalMax = maxValue;
                }
            });

            const xScale = scaleLinear().domain([0, globalMax - globalMin]).range([margin.left, width + margin.left]);

            let currentYOffset = 0;

            transcriptList.forEach((transcript, i) => {
                const { trxp, protDetails, accession } = transcript
                const segments = JSON.parse(trxp.transcript_segments || trxp[0]?.transcript_segments || '[]');
                if (segments.length === 0) return;

                let exons = segments.map(pair => pair.map(num => num - globalMin));
                
                if (protDetails && protDetails.length > 0 && protDetails[0].strand === -1) {
                    exons = reverse(exons, globalMax - globalMin);
                }
                
                const exonGaps = exons.slice(0, -1).map((exon, idx) => [exon[1], exons[idx + 1][0]]);
                
                const yOffset = currentYOffset + margin.top;

                // Add accession text, make clickable
                svg.append("text")
                    .attr("x", 10)
                    .attr("y", yOffset + heightPerTranscript / 2)
                    .attr("text-anchor", "start")
                    .attr("dominant-baseline", "middle")
                    .style("font-size", "12px")
                    .style("cursor", "pointer")
                    .style("fill", "blue")
                    .text(accession)
                    .on("click", () => {
                        setExpanded(prev => {
                            const newSet = new Set(prev);
                            if (newSet.has(i)) {
                                newSet.delete(i);
                            } else {
                                newSet.add(i);
                            }
                            return newSet;
                        });
                    });

                // Draw exons
                svg.selectAll(`.exons-${i}`)
                    .data(exons)
                    .join("path")
                    .attr("class", `exons-${i}`)
                    .attr("d", (exon) => `M${xScale(exon[0])},${yOffset + 10}L${xScale(exon[1])},${yOffset + 10}`)
                    .attr("fill", "none")
                    .attr("stroke", "black")
                    .attr("stroke-width", 4);

                // Draw exon gaps
                svg.selectAll(`.exonGaps-${i}`)
                    .data(exonGaps)
                    .join("path")
                    .attr("class", `exonGaps-${i}`)
                    .attr("d", (gap) => {
                        const gapHalf = gap[0] + (Math.abs(gap[1] - gap[0]) / 2);
                        return `M${xScale(gap[0])},${yOffset + 10}L${xScale(gapHalf)},${yOffset + 5}L${xScale(gap[1])},${yOffset + 10}`;
                    })
                    .attr("fill", "none")
                    .attr("stroke", "black")
                    .attr("stroke-width", 0.5);

                currentYOffset += heightPerTranscript;

                // If expanded, draw protein segments
                if (expanded.has(i)) {
                    // Sort proteins by start position
                    const sortedTrxp = [...trxp].sort((a, b) => JSON.parse(a.prot_segments)[0][0] - JSON.parse(b.prot_segments)[0][0]);
                    if (protDetails[0].strand === -1) {
                        sortedTrxp.sort((a, b) => JSON.parse(b.prot_segments)[0][1] - JSON.parse(a.prot_segments)[0][1]);
                    }

                    sortedTrxp.forEach((protein, j) => {
                        const protSegments = JSON.parse(protein.prot_segments).map(pair => pair.map(num => num - globalMin));
                        let segs = protSegments;
                        if (protDetails[0].strand === -1) {
                            segs = reverse(segs, globalMax - globalMin);
                        }

                        let segColor = "#7C83D2";
                        let segBorderColor = "#B1B3E5";
                        if (protein.prot_type === "cryptic") {
                            segColor = "#C77182";
                            segBorderColor = "#E6A0AD";
                        } else if (protein.prot_type === "isoform") {
                            segColor = "#E4C780";
                            segBorderColor = "#F0DBA8";
                        }

                        // Draw protein segments
                        const isHighlighted = protein.prot_acc === highlightedProtein;

                        if (isHighlighted) {
                            const glowLayers = [
                                { width: 12, opacity: 0.3 },
                                { width: 10, opacity: 0.5 },
                                { width: 8, opacity: 0.7 }
                            ];
                            glowLayers.forEach(layer => {
                                svg.selectAll(`.prot-segs-${i}-${j}-glow-${layer.width}`)
                                    .data(segs)
                                    .join("path")
                                    .attr("class", `prot-segs-${i}-${j}-glow-${layer.width}`)
                                    .attr("d", (seg) => `M${xScale(seg[0])},${yOffset + 20 + (30 * j)}L${xScale(seg[1])},${yOffset + 20 + (30 * j)}`)
                                    .attr("fill", "none")
                                    .attr("stroke", segBorderColor)
                                    .attr("stroke-width", layer.width)
                                    .attr("stroke-opacity", layer.opacity);
                            });
                        }

                        svg.selectAll(`.prot-segs-${i}-${j}`)
                            .data(segs)
                            .join("path")
                            .attr("class", `prot-segs-${i}-${j}`)
                            .attr("d", (seg) => `M${xScale(seg[0])},${yOffset + 20 + (30 * j)}L${xScale(seg[1])},${yOffset + 20 + (30 * j)}`)
                            .attr("fill", "none")
                            .attr("stroke", segColor)
                            .attr("stroke-width", 6);

                        // Add label
                        svg.selectAll(`.prot-label-${i}-${j}`)
                            .data([protein])
                            .join("text")
                            .attr("class", `prot-label-${i}-${j}`)
                            .attr("x", xScale(segs[0][0]))
                            .attr("y", yOffset + 35 + (30 * j))
                            .style("font-size", "12px")
                            .style("font-weight", isHighlighted ? "bold" : "normal")
                            .style("fill", isHighlighted ? "black" : "blue")
                            .style("cursor", isHighlighted ? "default" : "pointer")
                            .on("click", isHighlighted ? null : () => window.open(`https://test.openprot.org/proteins/HS/${protein.protein_seq_id}`, '_blank'))
                            .text(d => d.prot_acc)
                    });

                    currentYOffset += proteinPadding + (trxp.length * proteinRowHeight);
                }
            });
        }
    }, [transcriptList, expanded, highlightedProtein]);

    return (
        <svg ref={svgRef} width={width + margin.left + margin.right} height={totalHeight + margin.top + margin.bottom}></svg>
    )
}

export default GeneModelDrawer
