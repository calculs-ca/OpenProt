import {useEffect, useState} from "react";
import SiteHeader from "../components/SiteHeader.jsx";
import SiteFooter from "../components/SiteFooter.jsx";
import {fetchMsWorkSummary} from "../rest.js";

const ColorPct = ({value}) => {
    if (typeof value !== "number") {
        return "—"
    }
    let cls = "font-semibold text-red-600"
    if (value >= 100) cls = "font-bold text-green-700"
    else if (value >= 97) cls = "font-semibold text-green-600"
    else if (value >= 90) cls = "font-semibold text-amber-600"

    return <span className={cls}>{value}%</span>
}

const FinalOutputCell = ({expected, completed, pct}) =>
    <div className="flex items-baseline justify-end gap-2">
        <span className="text-slate-500 whitespace-nowrap">
            {completed === "—" || expected === "—"
                ? "—"
                : `${completed} / ${expected}`}
        </span>
        <ColorPct value={pct}/>
    </div>

export default () => {

    const [data, setData] = useState(null)
    const [error, setError] = useState(null)

    useEffect(() => {
        fetchMsWorkSummary()
            .then(res => {
                if (res.error || !res.rows) {
                    throw new Error(res.error || "malformed response")
                }
                setData(res.rows)
            })
            .catch(e => setError(String(e.message || e)))
    }, [])

    return <div className="flex flex-col min-h-screen bg-slate-50">
        <SiteHeader/>

        <div className="max-w-6xl w-full mx-auto px-4 py-6 flex-1">
            <div className="mb-6">
                <h1 className="text-2xl font-semibold text-blue-800">Data sources</h1>
                <p className="text-sm text-gray-500 mt-1">
                    Mass spectrometry datasets re-analysed for OpenProt — final filtered output per study.
                </p>
            </div>

            {
                error &&
                <div className="rounded bg-red-50 border border-red-200 text-red-700 px-4 py-3 text-sm">
                    {error}
                </div>
            }

            {
                !data && !error &&
                <div className="text-sm text-gray-500">Loading…</div>
            }

            {
                data && data.length === 0 &&
                <div className="text-sm text-gray-500">No data sources available.</div>
            }

            {
                data && data.length > 0 &&
                <div className="rounded border border-slate-200 bg-white shadow-sm overflow-x-auto">
                    <table className="w-full text-sm text-left text-gray-700 border-collapse">
                        <thead>
                            <tr className="bg-slate-100 text-xs uppercase tracking-wide text-slate-500">
                                <th className="px-3 py-2 border-b border-slate-300 text-left whitespace-nowrap">Study</th>
                                <th className="px-3 py-2 border-b border-slate-300 text-center">Closed search</th>
                                <th className="px-3 py-2 border-b border-slate-300 text-center">DMO</th>
                            </tr>
                        </thead>
                        <tbody>
                            {
                                data.map((row, idx) => (
                                    <tr key={idx} className="even:bg-slate-50 hover:bg-blue-50/50">
                                        <td className="px-3 py-2 border-b border-slate-200 font-mono text-xs whitespace-nowrap">
                                            {row.study}
                                        </td>
                                        <td className="px-3 py-2 border-b border-slate-200">
                                            <FinalOutputCell
                                                expected={row.cs_total}
                                                completed={row.cs_completed}
                                                pct={row.cs_pct}
                                            />
                                        </td>
                                        <td className="px-3 py-2 border-b border-slate-200">
                                            <FinalOutputCell
                                                expected={row.dmo_total}
                                                completed={row.dmo_completed}
                                                pct={row.dmo_pct}
                                            />
                                        </td>
                                    </tr>
                                ))
                            }
                        </tbody>
                    </table>
                </div>
            }
        </div>

        <SiteFooter/>
    </div>
}