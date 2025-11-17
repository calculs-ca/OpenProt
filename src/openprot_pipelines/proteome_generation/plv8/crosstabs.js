



export const crosstab = (query, rowId, catCol, valCol, cats) => {

  const rows = plv8.execute(query)
    _.chain()
     .groupBy(r => r[rowId])
     .toPairs()
     .map(([k, rows]) => {

        const valuesByCat = _
          .chain(rows)
          .map(r => [r[catCol], r[valCol]])
          .fromPairs()
          .value()

        return [
          k,
          ... _.map(cats, c => valuesByCat[c])
        ]
     })
     .value()

    json_populate_record
}