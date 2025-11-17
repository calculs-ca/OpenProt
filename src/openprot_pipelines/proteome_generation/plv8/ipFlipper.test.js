import {prepareStatement, logger, beautifyJson} from './plv8Helpers.js'
import {testSuite,functionTestCase}  from './testSuite.js'
import * as flip from './ipFlipper.js'

import expect from 'expect'


const getTT = ttId =>
  plv8.execute(
      "select * from transcript_translation tt where tt.transcript_translation_id = $1",[ttId]
  )[0]


export const getFlipInstructionForNonStartEndTT = (ttId) => {

    const log = logger(true)

    const ipTT = getTT(ttId)

    const [loadTTCols, stmtLoadTTCols, unipS] = flip.loadTTFunc(
      ["same_uniprot",
       "same_blast_uniprot"],
      [
      "same_prot_same_annot",
      "same_prot_other_annot",
      "same_blast_same_annot",
      "same_blast_other_annot"
    ])

    loadTTCols(ipTT)

    return flip.getFlipInstructioFor(ipTT)
}




/*
*
*  Cas de tests:
*
*  https://docs.google.com/spreadsheets/d/1TXmGBECRSr697z2HfFqjmyxovU-aPHQvmz0QL915Iug/edit#gid=102067567
*
**/

export const testStartEndFliping = () => {

  const fobj = {
    getFlipInstructionForNonStartEndTT
  }

  return testSuite([
    functionTestCase(flip, "get_flip_start_end_instruction",[878755], result =>
      expect(result.becomeIsoform).toBeTruthy()
    ),
    functionTestCase(flip, "get_flip_start_end_instruction",[1775828], result =>
      expect(result.becomeIsoform).toBeTruthy()
    ),
    functionTestCase(flip, "get_flip_start_end_instruction",[952686], result =>
      expect(result.becomeIsoform).toBeTruthy()
    ),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[742710], result => {
      expect(result).toMatchObject({
          becomeRef: 514099,
          becomeAccession: "J3KS97",
          flipType:"UniprotSameProtein"
      })
    }),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[1161152], result => {
      expect(result).toMatchObject({
        becomeAccession: "ENSP00000450789",
        flipType:"OtherAnnotation"
      })
      expect(result).toHaveProperty("becomeRef")
    }),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[1693920], result => {
      expect(result).toMatchObject({
          becomeAccession: "Q5VWJ6",
          flipType:"UniprotSameProtein"
      })
      expect(result).toHaveProperty("becomeRef")
    }),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[2349695], result => {
      expect(result).toMatchObject({
          flipType:"BlastSameAnnotation"
      })
      expect(result).toHaveProperty("becomeIsoform")
    }),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[1970246], result => {
      expect(result).toMatchObject({
          flipType:"BlastOtherAnnotation"
      })
      expect(result).toHaveProperty("becomeIsoform")
    }),
    functionTestCase(fobj, "getFlipInstructionForNonStartEndTT",[1851395], result => {
      expect(result).toMatchObject({
          flipType:"BlastUniprot"
      })
      expect(result).toHaveProperty("becomeIsoform")
    })
  ])()
}


export const testPostFlip = () => {

  const fobj = {
    validateTTFlip: getTT
  }

  return testSuite([
    functionTestCase(fobj, "validateTTFlip",[795453], result => {
      expect(result).toMatchObject({
          type:"reference",
          accession: "Q86UX2-4"
      })
    })
  ])
}