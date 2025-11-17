


export const beautifyJson = o => JSON.stringify(o, null, 2)+""


export const timeFuncInMiliseconds = f => {
  var b4InMs = Date.now()
  f()
  var afterInMs = Date.now()

  return afterInMs - b4InMs
}

export const timeFuncInSeconds = f =>
  timeFuncInMiliseconds(f) / 1000.0



export const logTrace = msg =>
  logger(true).message(msg)


export const logger = isDebug => {

  const doIt = (f) => {
    if(isDebug) {f()}
  }

  return {
    o: o => doIt(() => plv8.elog(NOTICE, JSON.stringify(o, null, 2))),
    message: msg => doIt(() => plv8.elog(NOTICE, msg))
  }
}

export const flatten = a =>
  [].concat.apply([], a.filter(e => e))


export const prepareStatement = (q, args) => {

  const hasArgs = (args && args.length > 0)

  const s = hasArgs ?
    plv8.prepare(q, args) :
    plv8.prepare(q)

  return {
    call: pars => {
      return s.execute(pars)
    },
    free: () => s.free(),
    cursor: pars => {
      const cursor = hasArgs ? s.cursor(pars) : s.cursor()
      return {
        each: (rowFunc) => {
          var r = null
          while(r = cursor.fetch()) {rowFunc(r)}
          cursor.close()
        }
      }
    }
  }
}


plv8.$preparedStatementCache = {}

export const prepareStatementCached = (q, args) => {

  let ps = plv8.$preparedStatementCache[q]

  if(ps) {
    return ps
  }

  //const log = logger(true)
  //log.message("Will prepare")

  ps = prepareStatement(q, args)

  plv8.$preparedStatementCache[q] = ps

  return ps
}