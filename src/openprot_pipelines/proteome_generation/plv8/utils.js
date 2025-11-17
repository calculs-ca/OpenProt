

export const genOpenProtAccession = (prefix, protSeqId) => {

  const sProtSeqId = "" + protSeqId

  if(sProtSeqId.length < 6) {
    return prefix + sProtSeqId.padStart(6, "0")
  }

  return prefix + sProtSeqId
}

export const genIPAccession = protSeqId =>
  genOpenProtAccession("IP_", protSeqId)

export const genIIAccession = protSeqId =>
  genOpenProtAccession("II_", protSeqId)
