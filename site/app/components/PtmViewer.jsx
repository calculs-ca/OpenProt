import { useState, useRef, useMemo } from "react";
import { HeaderWithModal } from "../utils.jsx";
import { useFetchProtModsDmo } from "../hooks.js";

// Distinct symbol + colour per modification type. Cycled by discovery order.
const PALETTE = ['#2563eb', '#dc2626', '#16a34a', '#9333ea', '#ea580c',
                 '#0891b2', '#ca8a04', '#db2777', '#4f46e5', '#65a30d'];
const SHAPES  = ['●', '■', '▲', '◆', '★', '✚', '▼', '⬟', '◐', '✦'];

const WINDOW = 40;   // residues shown in the magnified view
const CELL = 14;     // px per residue in the magnified view
const TRACK_W = 560; // px width of the full-length overview track

const modKey = m => (m.unimod_id != null ? `U:${m.unimod_id}` : `mod:${m.mod_mass_spec_id}`);

const PtmViewer = ({species_sn, protein_seq_id, protein_sequence}) => {
    const {isReady, prot_mods} = useFetchProtModsDmo({species_sn, protein_seq_id});

    const seq = protein_sequence || "";
    const L = seq.length;
    const maxStart = Math.max(0, L - WINDOW);

    const [windowStart, setWindowStart] = useState(0);
    const trackRef = useRef(null);

    // Assign a symbol/colour to each distinct modification type (stable order).
    const {types, typeByKey} = useMemo(() => {
        const byKey = new Map();
        for (const m of prot_mods) {
            const k = modKey(m);
            if (!byKey.has(k)) {
                const i = byKey.size;
                byKey.set(k, {
                    key: k,
                    unimod_id: m.unimod_id,
                    full_name: m.full_name,
                    unimod_link: m.unimod_link,
                    mass: m.mass,
                    color: PALETTE[i % PALETTE.length],
                    shape: SHAPES[i % SHAPES.length],
                    count: 0,
                });
            }
            byKey.get(k).count += 1;
        }
        return {types: Array.from(byKey.values()), typeByKey: byKey};
    }, [prot_mods]);

    // Index PTMs by 1-based protein position.
    const ptmsByPos = useMemo(() => {
        const map = new Map();
        for (const m of prot_mods) {
            const pos = m.mod_prot_pos;
            if (!map.has(pos)) map.set(pos, []);
            map.get(pos).push(m);
        }
        return map;
    }, [prot_mods]);

    const clampStart = s => Math.max(0, Math.min(maxStart, s));

    // Move the window so it is centred on the residue under clientX on the track.
    const moveToClientX = clientX => {
        const el = trackRef.current;
        if (!el) return;
        const rect = el.getBoundingClientRect();
        const frac = (clientX - rect.left) / rect.width;
        const centerResidue = Math.round(frac * L);
        setWindowStart(clampStart(centerResidue - Math.floor(WINDOW / 2)));
    };

    const onTrackPointerDown = e => {
        e.preventDefault();
        moveToClientX(e.clientX);
        const onMove = ev => moveToClientX(ev.clientX);
        const onUp = () => {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', onUp);
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
    };

    const posToTrackX = pos => ((pos - 1) / Math.max(1, L)) * TRACK_W;

    const windowEnd = Math.min(L, windowStart + WINDOW); // exclusive residue index
    const visible = seq.slice(windowStart, windowEnd);

    // Height budget for the magnified view: ruler + letters + stacked markers.
    const maxStack = useMemo(() => {
        let mx = 1;
        for (let i = windowStart; i < windowEnd; i++) {
            const n = (ptmsByPos.get(i + 1) || []).length;
            if (n > mx) mx = n;
        }
        return mx;
    }, [ptmsByPos, windowStart, windowEnd]);

    const rulerY = 12;
    const letterY = 32;
    const markerTop = 44;
    const magW = WINDOW * CELL;
    const magH = markerTop + maxStack * 16 + 6;

    return (
        <div className="shadow-[0px_0px_6px_0px_rgba(0,0,0,0.2)] rounded p-3 mt-3 mr-3">
            <div className="border-b width-full border-slate-200">
                <HeaderWithModal title="Post-Translational Modifications">
                    <p>Visualization of post-translational modifications (PTMs) detected on this protein.</p>
                    <p>Slide the cursor along the protein to magnify a region; symbols under the sequence mark PTM sites. The legend maps each symbol to its Unimod accession.</p>
                </HeaderWithModal>
            </div>

            {!isReady ? (
                <div className="mt-4 h-40 animate-pulse rounded bg-slate-100" />
            ) : L === 0 ? (
                <div className="mt-4 text-slate-500 text-sm">No protein sequence available.</div>
            ) : prot_mods.length === 0 ? (
                <div className="mt-4 rounded border border-dashed border-slate-300 bg-slate-50 p-6 text-slate-500">
                    No post-translational modifications reported for this protein.
                </div>
            ) : (
                <div className="mt-4 flex flex-col gap-4 lg:flex-row">
                    {/* left: overview track + magnified region */}
                    <div className="flex-1">
                        {/* full-length overview with draggable cursor */}
                        <svg
                            ref={trackRef}
                            width={TRACK_W}
                            height={34}
                            className="cursor-pointer select-none"
                            onPointerDown={onTrackPointerDown}
                        >
                            {/* protein backbone */}
                            <line x1={0} y1={17} x2={TRACK_W} y2={17} stroke="#cbd5e1" strokeWidth={4} strokeLinecap="round" />
                            {/* PTM ticks along the whole length */}
                            {prot_mods.map((m, i) => {
                                const t = typeByKey.get(modKey(m));
                                return (
                                    <line key={i}
                                        x1={posToTrackX(m.mod_prot_pos)} y1={9}
                                        x2={posToTrackX(m.mod_prot_pos)} y2={25}
                                        stroke={t.color} strokeWidth={1.5} />
                                );
                            })}
                            {/* window cursor */}
                            <rect
                                x={(windowStart / Math.max(1, L)) * TRACK_W}
                                y={4}
                                width={(WINDOW / Math.max(1, L)) * TRACK_W}
                                height={26}
                                fill="#3b82f6" fillOpacity={0.18}
                                stroke="#3b82f6" strokeWidth={1.5} rx={2}
                            />
                        </svg>
                        <div className="text-xs text-slate-400">
                            residues {windowStart + 1}–{windowEnd} of {L}
                        </div>

                        {/* magnified sequence + PTM symbols */}
                        <svg width={magW} height={magH} className="mt-2 select-none">
                            {/* position ruler: label every 10 residues */}
                            {visible.split('').map((_, i) => {
                                const pos = windowStart + i + 1;
                                if (pos % 10 !== 0) return null;
                                const x = i * CELL + CELL / 2;
                                return (
                                    <g key={`r${i}`}>
                                        <text x={x} y={rulerY} textAnchor="middle" fontSize="8" fill="#94a3b8">{pos}</text>
                                        <line x1={x} y1={rulerY + 2} x2={x} y2={rulerY + 6} stroke="#cbd5e1" />
                                    </g>
                                );
                            })}
                            {/* residues */}
                            {visible.split('').map((aa, i) => (
                                <text key={`a${i}`}
                                    x={i * CELL + CELL / 2} y={letterY}
                                    textAnchor="middle" fontFamily="monospace" fontSize="14"
                                    fill={ptmsByPos.has(windowStart + i + 1) ? "#0f172a" : "#64748b"}
                                    fontWeight={ptmsByPos.has(windowStart + i + 1) ? 700 : 400}
                                >{aa}</text>
                            ))}
                            {/* PTM symbols, stacked when several share a position */}
                            {visible.split('').flatMap((_, i) => {
                                const pos = windowStart + i + 1;
                                const mods = ptmsByPos.get(pos) || [];
                                const x = i * CELL + CELL / 2;
                                return mods.map((m, j) => {
                                    const t = typeByKey.get(modKey(m));
                                    return (
                                        <text key={`m${i}-${j}`}
                                            x={x} y={markerTop + j * 16}
                                            textAnchor="middle" fontSize="12" fill={t.color}
                                        >{t.shape}
                                            <title>{`${t.key}${t.full_name ? ' – ' + t.full_name : ''} @ ${pos}`}</title>
                                        </text>
                                    );
                                });
                            })}
                        </svg>
                    </div>

                    {/* right: legend table */}
                    <div className="lg:w-72">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="border-b border-slate-200 text-left text-slate-500">
                                    <th className="py-1 pr-2 font-medium">Symbol</th>
                                    <th className="py-1 pr-2 font-medium">Unimod</th>
                                    <th className="py-1 pr-2 font-medium">Modification</th>
                                    <th className="py-1 pr-2 font-medium text-right">Sites</th>
                                </tr>
                            </thead>
                            <tbody>
                                {types.map(t => (
                                    <tr key={t.key} className="border-b border-slate-100 last:border-0">
                                        <td className="py-1 pr-2 text-lg" style={{color: t.color}}>{t.shape}</td>
                                        <td className="py-1 pr-2">
                                            {t.unimod_id != null ? (
                                                <a href={t.unimod_link || `https://www.unimod.org/modifications_view.php?editid1=${t.unimod_id}`}
                                                   target="_blank" rel="noopener noreferrer"
                                                   className="text-blue-600 hover:underline">
                                                    U:{t.unimod_id}
                                                </a>
                                            ) : <span className="text-slate-400">—</span>}
                                        </td>
                                        <td className="py-1 pr-2">{t.full_name || <span className="text-slate-400">—</span>}</td>
                                        <td className="py-1 pr-2 text-right font-mono">{t.count}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </div>
    );
};

export default PtmViewer;
