import { listify } from 'radash'

export const SimpleDictTable = ({colDefs, rows, renderCell}) =>
    <table className="w-full text-sm text-left text-gray-700 border-collapse">
        <thead>
            <tr>
            {
                listify(
                    colDefs,
                    (k, label) =>
                        <th
                            key={k}
                            className="px-3 py-2 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500 border-b border-slate-300 whitespace-nowrap"
                        >
                            {label}
                        </th>
                )
            }
            </tr>
        </thead>
        <tbody>
        {
            rows.map(
                (o,idx) => <tr key={`r-${idx}`}>
                    {
                        listify(
                            colDefs,
                            (k, _) =>
                                <td
                                    key={`r${idx}-${k}`}
                                    className="px-3 py-2 border-b border-slate-200"
                                >
                                    {renderCell?.[k] ? renderCell[k](o[k], o) : o[k]}
                                </td>
                        )
                    }
                </tr>
            )
        }
        </tbody>
    </table>
