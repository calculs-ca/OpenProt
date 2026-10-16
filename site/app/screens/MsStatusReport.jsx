import {useEffect, useMemo, useState} from "react";
import SiteHeader from "../components/SiteHeader.jsx";
import SiteFooter from "../components/SiteFooter.jsx";
import {fetchMsWorkSummary} from "../rest.js";

const ColorPct = ({value}) => {
    if (typeof value !== "number") {
        return "—"
    }
    let cls = "font-semibold text-green-600"
    if (value >= 100) cls = "font-bold text-green-700"
    else if (value < 50) cls = "font-semibold text-amber-600"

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

const SortButton = ({active, dir, onClick}) =>
    <button
        onClick={onClick}
        className={`inline-flex items-center gap-0.5 select-none ${
            active ? "text-blue-700" : "text-slate-500 hover:text-blue-600"
        }`}
    >
        <span className="flex flex-col leading-none">
            <span className={`text-[0.55rem] ${active && dir === "asc" ? "opacity-100" : "opacity-25"}`}>▲</span>
            <span className={`text-[0.55rem] -mt-0.5 ${active && dir === "desc" ? "opacity-100" : "opacity-25"}`}>▼</span>
        </span>
    </button>

const SortableHeader = ({label, sortKey, sort, onSort, className = ""}) =>
    <th className={`px-3 py-2 border-b border-slate-300 ${className}`}>
        <span className="inline-flex items-center gap-1">
            <span>{label}</span>
            <SortButton
                active={sort.key === sortKey}
                dir={sort.dir}
                onClick={() => onSort(sortKey)}
            />
        </span>
    </th>

const getInstrumentText = row =>
    row.instruments && row.instruments.length ? row.instruments.join(", ") : "—"

const cellValue = (row, key) => {
    switch (key) {
        case "study": return row.study
        case "instruments": return getInstrumentText(row).toLowerCase()
        case "publication": return `${row.publication_title || ""} ${row.first_author || ""}`.toLowerCase()
        case "cs": return row.cs_pct ?? -1
        case "dmo": return row.dmo_pct ?? -1
        default: return ""
    }
}

const compare = (a, b, key) => {
    const va = cellValue(a, key)
    const vb = cellValue(b, key)
    if (typeof va === "number" && typeof vb === "number") {
        return va - vb
    }
    return String(va).localeCompare(String(vb))
}

export default () => {

    const [data, setData] = useState(null)
    const [error, setError] = useState(null)
    const [sort, setSort] = useState({key: "study", dir: "asc"})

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

    const onSort = key => {
        setSort(prev => prev.key === key
            ? {key, dir: prev.dir === "asc" ? "desc" : "asc"}
            : {key, dir: key === "study" || key === "instruments" || key === "publication" ? "asc" : "desc"})
    }

    const sortedRows = useMemo(() => {
        if (!data) return []
        const dir = sort.dir === "asc" ? 1 : -1
        return [...data].sort((a, b) => compare(a, b, sort.key) * dir)
    }, [data, sort])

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
                sortedRows.length > 0 &&
                <div className="rounded border border-slate-200 bg-white shadow-sm overflow-x-auto">
                    <table className="w-full text-sm text-left text-gray-700 border-collapse">
                        <thead>
                            <tr className="bg-slate-100 text-xs uppercase tracking-wide text-slate-500">
                                <SortableHeader
                                    label="Study"
                                    sortKey="study"
                                    sort={sort}
                                    onSort={onSort}
                                    className="text-left"
                                />
                                <SortableHeader
                                    label="Instrument"
                                    sortKey="instruments"
                                    sort={sort}
                                    onSort={onSort}
                                />
                                <SortableHeader
                                    label="Publication"
                                    sortKey="publication"
                                    sort={sort}
                                    onSort={onSort}
                                />
                                <SortableHeader
                                    label="Closed search"
                                    sortKey="cs"
                                    sort={sort}
                                    onSort={onSort}
                                    className="text-right"
                                />
                                <SortableHeader
                                    label="DMO"
                                    sortKey="dmo"
                                    sort={sort}
                                    onSort={onSort}
                                    className="text-right"
                                />
                            </tr>
                        </thead>
                        <tbody>
                            {
                                sortedRows.map((row, idx) => (
                                    <tr key={idx} className="even:bg-slate-50 hover:bg-blue-50/50">
                                        <td className="px-3 py-2 border-b border-slate-200 font-mono text-xs whitespace-nowrap">
                                            {
                                                row.source_url
                                                    ? <a
                                                        href={row.source_url}
                                                        target="_blank"
                                                        rel="noopener noreferrer"
                                                        className="text-blue-700 underline hover:font-semibold"
                                                    >
                                                        {row.study}
                                                    </a>
                                                    : row.study
                                            }
                                        </td>
                                        <td className="px-3 py-2 border-b border-slate-200 text-slate-700">
                                            {row.instruments && row.instruments.length
                                                ? row.instruments.join(", ")
                                                : <span className="text-slate-400">—</span>}
                                        </td>
                                        <td className="px-3 py-2 border-b border-slate-200 text-slate-700">
                                            {
                                                row.publication_title
                                                    ? <span>
                                                        {row.publication_title}
                                                        {
                                                            row.first_author &&
                                                            <span className="ml-1 text-xs text-slate-400 italic">
                                                                ({row.first_author} et al.)
                                                            </span>
                                                        }
                                                    </span>
                                                    : <span className="text-slate-400">—</span>
                                            }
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