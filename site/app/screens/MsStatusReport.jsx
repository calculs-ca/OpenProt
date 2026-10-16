import {useEffect, useState} from "react";
import SiteHeader from "../components/SiteHeader.jsx";
import SiteFooter from "../components/SiteFooter.jsx";
import {fetchMsWorkSummary} from "../rest.js";

const thousandSeparator = n =>
    (n ?? 0).toLocaleString("en-CA")

const pct = n => typeof n === "number" ? `${n}%` : (n ?? "—")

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

const SectionTitle = ({children, subtitle}) =>
    <div className="mb-1">
        <h3 className="text-sm font-semibold text-gray-700">{children}</h3>
        {subtitle && <p className="text-xs text-gray-400">{subtitle}</p>}
    </div>

const Metric = ({label, value, valueClass = ""}) =>
    <div className="flex flex-col items-center px-2 py-1 border-r border-slate-200 last:border-r-0">
        <span className={`text-sm whitespace-nowrap ${valueClass}`}>{value}</span>
        <span className="text-[0.6rem] uppercase tracking-wide text-slate-400">{label}</span>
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

    const sumRows = (rows, keys) => {
        const total = {}
        keys.forEach(k => {
            total[k] = rows.reduce((acc, row) => acc + (row[k] ?? 0), 0)
        })
        return total
    }

    const totals = data && data.length
        ? sumRows(data, [
            "expected_cs", "cs_results", "cs_failed", "cs_no_result",
            "expected_cs_filter", "cs_filter_completed", "cs_filter_failed",
            "expected_dmo", "dmo_results", "dmo_failed", "dmo_no_result",
            "expected_dmo_filter", "dmo_filter_completed", "dmo_filter_failed",
        ])
        : null

    return <div className="flex flex-col min-h-screen bg-slate-50">
        <SiteHeader/>

        <div className="max-w-7xl w-full mx-auto px-4 py-6 flex-1">
            <div className="mb-6">
                <h1 className="text-2xl font-semibold text-blue-800">Mass spectrometry analysis status</h1>
                <p className="text-sm text-gray-500 mt-1">
                    Progress of the closed and DMO (mass-shift) searches per study chunk, from the pipeline work-summary database.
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
                <div className="text-sm text-gray-500">Loading status…</div>
            }

            {
                data && data.length === 0 &&
                <div className="text-sm text-gray-500">No work summary data available.</div>
            }

            {
                totals &&
                <div className="mb-8 rounded border border-slate-200 bg-white p-4 shadow-sm">
                    <SectionTitle subtitle="All chunks combined">
                        Totals
                    </SectionTitle>
                    <div className="flex flex-wrap -mx-0 mt-2">
                        <Metric label="CS expected" value={thousandSeparator(totals.expected_cs)}/>
                        <Metric label="CS results" value={thousandSeparator(totals.cs_results)}/>
                        <Metric
                            label="CS %"
                            value={<ColorPct value={totals.expected_cs ? Math.round(10000 * totals.cs_results / totals.expected_cs) / 100 : 0}/>}
                        />
                        <Metric label="CS failed" value={thousandSeparator(totals.cs_failed)}/>
                        <Metric label="CS no result" value={thousandSeparator(totals.cs_no_result)}/>
                        <Metric label="Filter expected" value={thousandSeparator(totals.expected_cs_filter)}/>
                        <Metric label="Filter completed" value={thousandSeparator(totals.cs_filter_completed)}/>
                        <Metric
                            label="Filter %"
                            value={<ColorPct value={totals.expected_cs_filter ? Math.round(10000 * totals.cs_filter_completed / totals.expected_cs_filter) / 100 : 0}/>}
                        />
                        <Metric label="DMO expected" value={thousandSeparator(totals.expected_dmo)}/>
                        <Metric label="DMO results" value={thousandSeparator(totals.dmo_results)}/>
                        <Metric
                            label="DMO %"
                            value={<ColorPct value={totals.expected_dmo ? Math.round(10000 * totals.dmo_results / totals.expected_dmo) / 100 : 0}/>}
                        />
                        <Metric label="DMO failed" value={thousandSeparator(totals.dmo_failed)}/>
                        <Metric label="DMO filter completed" value={thousandSeparator(totals.dmo_filter_completed)}/>
                        <Metric
                            label="DMO filter %"
                            value={<ColorPct value={totals.expected_dmo_filter ? Math.round(10000 * totals.dmo_filter_completed / totals.expected_dmo_filter) / 100 : 0}/>}
                        />
                    </div>
                </div>
            }

            {
                data && data.length > 0 &&
                <div className="overflow-x-auto rounded border border-slate-200 bg-white shadow-sm">
                    <table className="w-full text-sm text-left text-gray-700 border-collapse">
                        <thead>
                            <tr className="bg-slate-100 text-xs uppercase tracking-wide text-slate-500">
                                <th className="px-3 py-2 border-b border-slate-300 whitespace-nowrap text-left">Chunk</th>
                                <th colSpan={4} className="px-1 py-2 border-b border-slate-300 text-center">Closed search</th>
                                <th colSpan={2} className="px-1 py-2 border-b border-slate-300 text-center">Filter</th>
                                <th colSpan={4} className="px-1 py-2 border-b border-slate-300 text-center">DMO</th>
                                <th colSpan={2} className="px-1 py-2 border-b border-slate-300 text-center">DMO filter</th>
                            </tr>
                            <tr className="bg-slate-50 text-[0.65rem] uppercase tracking-wide text-slate-400">
                                <th className="px-3 py-1.5 border-b border-slate-200"></th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Expected</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Results</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">%</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Failed</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Expected</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Done</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Expected</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Results</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">%</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Failed</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Expected</th>
                                <th className="px-1 py-1.5 border-b border-slate-200 text-right">Done</th>
                            </tr>
                        </thead>
                        <tbody>
                            {
                                data.map(row => (
                                    <tr key={row.chunk} className="even:bg-slate-50 hover:bg-blue-50/50">
                                        <td className="px-3 py-2 border-b border-slate-200 font-mono text-xs">{row.chunk}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-slate-500">{thousandSeparator(row.expected_cs)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right">{thousandSeparator(row.cs_results)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right"><ColorPct value={row.cs_pct}/></td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-red-600">{row.cs_failed || "—"}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-slate-500">{thousandSeparator(row.expected_cs_filter)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right">{thousandSeparator(row.cs_filter_completed)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-slate-500">{thousandSeparator(row.expected_dmo)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right">{thousandSeparator(row.dmo_results)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right"><ColorPct value={row.dmo_pct}/></td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-red-600">{row.dmo_failed || "—"}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right text-slate-500">{thousandSeparator(row.expected_dmo_filter)}</td>
                                        <td className="px-1 py-2 border-b border-slate-200 text-right">{thousandSeparator(row.dmo_filter_completed)}</td>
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