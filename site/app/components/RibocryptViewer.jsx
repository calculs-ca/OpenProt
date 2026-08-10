import { useState } from "react";
import { HeaderWithModal } from "../utils.jsx";
import { useRibocrypt, useRibocryptDetails } from "../hooks.js";

// Ribocrypt viewer.
// Consumes /proteins/:id/ribocrypt (see routes.py :: ribocrypt) which returns
// one row per (transcript_translation, transcript) pairing with quality
// scores (PIF, UNI, DROPOFF, Measured_TE, RiboNN_TE). Selecting a row loads
// per-ORF ribo-seq coverage from /proteins/:tt_id/ribocrypt_details (see
// routes.py :: ribocrypt_details). The D3 visualization will render here; for
// now the panel shows a placeholder and a raw table preview once the API
// responds.
const RibocryptViewer = ({species_sn, protein_seq_id}) => {
    const {isReady, rows} = useRibocrypt({species_sn, protein_seq_id});

    const [selectedTtId, setSelectedTtId] = useState(null);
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
                    <div className="mt-4 flex h-48 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                        <div className="text-center">
                            <div className="text-sm font-medium">Ribocrypt visualization coming soon</div>
                            {selectedTtId === null ? (
                                <div className="text-xs mt-1">D3 chart placeholder — select a transcript below to load coverage</div>
                            ) : !detailsReady ? (
                                <div className="text-xs mt-1">Loading coverage for tt_id {selectedTtId}…</div>
                            ) : coverage === null ? (
                                <div className="text-xs mt-1">No coverage data available for tt_id {selectedTtId}</div>
                            ) : (
                                <div className="text-xs mt-1">D3 chart placeholder — {coverage.length} coverage point{coverage.length === 1 ? '' : 's'} loaded for tt_id {selectedTtId}</div>
                            )}
                        </div>
                    </div>

                    <div className="mt-4 overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="border-b border-slate-200 text-left text-slate-500">
                                    <th className="py-1 pr-3 font-medium">ORF acc.</th>
                                    <th className="py-1 pr-3 font-medium">Type</th>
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
                                        <td className="py-1 pr-3 font-mono">{r.prot_acc}</td>
                                        <td className="py-1 pr-3">{r.prot_type}</td>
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
