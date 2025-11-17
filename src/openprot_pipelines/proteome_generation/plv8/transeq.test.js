
import {splitTranseqFrame,transeqWithRaw,splitTranseqFrameKeep29OrLonger, parseTranseqRaw} from './transeq.js'
import {prepareStatement, logger, beautifyJson} from './plv8Helpers.js'
import {testSuite,functionTestCase,testCase, testFunction}  from './testSuite.js'
import {generateTTsFromTranscript} from './predictionPipeline.js'
import {getDNASequenceForTranscriptId,alignProteinSegmentOnDNALocations} from './genomicFuncs.js'

import _ from 'lodash'
import expect from 'expect'


const transeqFuncvalidators = {

  validateTranseqWithExistingTranscript: (transcriptId, isMT, postValidation) => {


    const rsr = transeqWithRaw(getDNASequenceForTranscriptId(transcriptId), "F", isMT ? 2: 0)

    const tseqRes = rsr.results

    const splitTranseqFrameAndfilterLessThan30 = transeqFrame =>
      splitTranseqFrameKeep29OrLonger(transeqFrame)
        .filter(i=>i)

    //const log = logger(true)

    const prots = _.chain([tseqRes["1"],tseqRes["2"],tseqRes["3"]])
      .filter(i=>i)
      .map(splitTranseqFrameKeep29OrLonger)
      .flatten()
      .value()
      .sort()

    const tts = plv8.execute(
      `select tt.accession, ps.sequence, tt.segments, tt.frame
       from transcript_translation tt
       join protein_seq ps on tt.protein_seq_id = ps.protein_seq_id
       where tt.transcript_id = $1
      `, [transcriptId])

    const ttProts = tts.map(r => r.sequence).sort()

    expect(prots).toEqual(ttProts)

    if(postValidation) {
      postValidation(tts, tseqRes)
    }
  },
  validateTTLocGeneration: (transcriptId, isMT) =>
    transeqFuncvalidators.validateTranseqWithExistingTranscript(transcriptId, isMT, (tts,tseqRes) => {

      const log = logger(true)

      const transcript = plv8.execute(
        `select t.*
         from transcript t
         where t.transcript_id = $1
        `, [transcriptId])[0]


      tts.forEach(tt => {

        const expectedTTSegments = tt.segments
        const knownProtOfThisT = tt.sequence
        const allOfTranscriptToProteinSeq = tseqRes[`${tt.frame}`]

        const prots = splitTranseqFrameKeep29OrLonger(allOfTranscriptToProteinSeq)

        if(prots.length > 1) {
          return
        }
        //expect(prots).toEqual([knownProtOfThisT])

        const ttLocations = alignProteinSegmentOnDNALocations(
          allOfTranscriptToProteinSeq,
          transcript.segments,
          transcript.strand,
          tt.sequence,
          {applyBioPerlFix: true, addStopCodon: true}
        )

        expect(ttLocations).toEqual(
          expectedTTSegments.map(([s, e]) => [s, e+1]) // bioperl "fix"
        )
      })
    })
}


const _transeqTestOnExistingTranscripts = validateFuncName => () => testSuite([

    // strand 1 1 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[394714]),
    // strand 1 1 exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[467964]),
    // strand -1 1 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[151726]),
    // strand -1 1 exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[323979]),
    // strand 1 10 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[107535]),
    // strand 1 10 exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[296899]),
    // strand -1 10 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[161777]),
    // strand -1 10 exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[296753]),
    // strand 1 many exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[139168]),
    // strand 1 many exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[319535]),
    // strand -1 many exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[96654]),
    // strand -1 many exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[413470]),

    // strand 1 MT 1 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[165381, true]),
    // strand -1 MT 1 exon ncbi
    functionTestCase(transeqFuncvalidators, validateFuncName,[165382, true]),
    // strand -1 MT 1 exon ensembl
    functionTestCase(transeqFuncvalidators, validateFuncName,[485510, true]),

    functionTestCase(transeqFuncvalidators, validateFuncName,[162857])
])()


const baseTranseqTests = () => testSuite([

    testCase("test splitTranseqFrame 1", () => {
      expect(splitTranseqFrame("MXXXX*MYYY")).toEqual(["MXXXX"])
    }),
    testCase("test splitTranseqFrame 2", () => {
      expect(splitTranseqFrame("MXXXX*MYYY*")).toEqual(["MXXXX","MYYY"])
    }),
    testCase("test splitTranseqFrame 3", () => {
      expect(splitTranseqFrame("MXXXXMYYY")).toEqual([])
    }),
    testCase("test Transeq and splitTranseqFrame", () => {
      const rsr = transeqWithRaw(getDNASequenceForTranscriptId(323979), "F", 0)
      const seqs = splitTranseqFrame(rsr.results["2"]).filter(s => s.length >= 29)
      expect(seqs).toContain("MLFKYIQRNLNSAYIITLEYLNYIFEKCT")
    })
    ,testCase("test empty ", () => {
      // "mauvais" transcript Ensembl: https://genome.ucsc.edu/cgi-bin/hgTracks?db=hg38&lastVirtModeType=default&lastVirtModeExtraState=&virtModeType=default&virtMode=0&nonVirtPosition=&position=chrM%3A4244-4267&hgsid=649736521_QThT4MChlsxpvO30YNLu2hQBOVOe
      const rsr = transeqWithRaw(getDNASequenceForTranscriptId(485499), "F", 2)
      const results = rsr.results
      const transeqRes = [results["1"],results["2"],results["3"]].filter(i=>i)
      expect(transeqRes.length).toBeGreaterThan(0)
      const seqs = transeqRes.map(splitTranseqFrame).filter(s => s.length >= 29)
      expect(seqs).toEqual([])
    })
    ,testCase("test frame 2 of transcript 162857 ", () => {

      const log = logger(true)
      const rsr = transeqWithRaw(getDNASequenceForTranscriptId(162857), "6", 0)
      const results = rsr.results
      expect(results["2"]).toContain("MVGRPIGPCPRPPDPTEFGNPGAIHTLSF")

      const seqs = splitTranseqFrame(results["2"]).filter(s => s.length >= 29)
      expect(seqs).toContain("MVGRPIGPCPRPPDPTEFGNPGAIHTLSF")
    })
])()

export const transeqTestOnExistingTranscripts = _transeqTestOnExistingTranscripts("validateTranseqWithExistingTranscript")

export const validateTTLocGeneration = _transeqTestOnExistingTranscripts("validateTTLocGeneration")

export const testTranseqOnCryptics = () => testSuite([
  //strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1335868
  })])()


const sampleTranseqRaw = `
>in_1
AGHIMEFSQDQHGSRFIQLKLERATPAERQLVFNEILQAAYQLMVDVFGNYVIQKFFEFG
SLEQKLALAERIRGHVLSLALQMYGCRVIQKALEFIPSDQQVINEMVRELDGHVLKCVKD
QNGNHVVQKCIECVQPQSLQFIIDAFKGQDQYGNYVIQHVLEHGRPEDKSKIVAEIRGNV
LVLSQHKFASNVVEKCVTHASRTERAVLIDEVCTMNDGPHSALYTMMX
>in_2
LDI*WNFPKTSMGPDSFS*NWSVPHQLSASLSSMKSSRLPTNSWWMCLVITSFRSSLNLA
VLNRSWLWQNGFEATSCHWHYRCMAAVLSRKLLSLFLQTSR*LMRWFGN*MAMS*SV*KI
RMAITWFRNALNVYSPSLCNLSSMRLRDRINMEIM*SNMYWSTVVLRIKAKL*QKSEAMY
LY*VSTNLQAMLWRSVLLTPHVRSALCSSMRCAP*TTVPTVPYTP**X
>in_3
WTYNGIFPRPAWVQIHSAETGACHTS*APACLQ*NPPGCLPTHGGCVW*LRHSEVL*IWQ
S*TEAGFGRTDSRPRPVIGTTDVWLPCYPESS*VYSFRPAGN**DGSGTRWPCLEVCERS
EWQSRGSEMH*MCTAPVFAIYHRCV*GTGSIWKLCNPTCTGARSS*G*KQNCSRNPRQCT
CIESAQICKQCCGEVCYSRLTYGARCAHR*GVHHERRSPQCLIHHDE
>in_4
FIMVYKALWGPSFMVHTSSMSTARSVREA*VTHFSTTLLANLC*LNTSTLPRISATILLL
SSGRPCSSTCWIT*FPY*SCPLNASMINCKDWGCTHSMHF*TT*LPF*SFTHFKTWPSSS
RTISLITCWSEGINSRAFWITRQPYICSANDRTWPRIRSAKASFCSRLPNSKNF*MT*LP
NTSTMSW*AAWRISLKTSWRSAGVARSSFS*MNLDPCWSWENSIICPA
>in_5
SSWCIRHCGDRRSWCTPHR*AQRAPYVRRE*HTSPQHCLQICADSIQVHCLGFLLQFCFY
PQDDRAPVHVGLHNFHIDPVP*THR**IAKTGAVHIQCISEPRDCHSDLSHTSRHGHLVP
EPSH*LPAGLKE*TQELSG*HGSHTSVVPMTGRGLESVLPKPASVQDCQIQRTSE*RNYQ
THPP*VGRQPGGFH*RQAGAQLVWHAPVSAE*IWTHAGLGKIPLYVQX
>in_6
HHGV*GTVGTVVHGAHLIDEHSALRT*GVSNTLLHNIACKFVLTQYKYIASDFCYNFAFI
LRTTVLQYMLDYIISILILSLKRIDDKLQRLGLYTFNAFLNHVIAILIFHTLQDMAI*FP
NHLINYLLV*RNKLKSFLDNTAAIHL*CQ*QDVASNPFCQSQLLFKTAKFKELLNDVITK
HIHHELVGSLEDFIEDKLALSWCGTLQFQLNESGPMLVLGKFHYMSS
`

const parseTranseqRawAndExtractOffsetsAndTTs = ({transcriptId}) => {

  const log = logger(true)

  const transcript = plv8.execute(
    `select t.*
     from transcript t
     where t.transcript_id = $1
    `, [transcriptId])[0]

  const tts = plv8.execute(
    `select tt.*, p.sequence
     from transcript_translation tt
     join protein_seq p on p.protein_seq_id = tt.protein_seq_id
     where tt.transcript_id = $1
    `, [transcriptId])

  const ttBySequence = seq => _.find(tts, tt => tt.sequence == seq)

  const allProtSeqsInDb = _.filter(tts, tt => tt.sequence)
  const res =  generateTTsFromTranscript(transcript, [1, 2, 3], true)
  const allPredictedSeqs = _.filter(res, tt => tt.sequence)

  //log.o(res)

  res.forEach(pred => {

    //log.message(pred.sequence)

    const predInDb = ttBySequence(pred.sequence)

    if(!predInDb) {
      throw `predicted prot seq ${pred.sequence} frame ${pred.frame} transcript ${transcriptId} not found in db`
    }

    expect(pred.sequence).toEqual(predInDb.sequence)
    expect(pred.segments).toEqual(predInDb.segments)
    expect(pred.frame).toEqual(predInDb.frame)
  })

  return res
}

export const testParseTranseqRawAndExtractOffsetsAndTTs = () => testSuite(_.flatten([


  // annot 5, transcripts with only reference TTs :
  [87056,
  127077,
  145398,
  154387,
  158625,
  158626,
  159436,
  164174
  ].map(tId => testFunction("testParseTranseqRawAndExtractOffsetsAndTTs", parseTranseqRawAndExtractOffsetsAndTTs, {transcriptId: tId})),

  // annot 15 with only reference TTs :
  [335894,
  413570,
  419883,
  487771].map(tId => testFunction("testParseTranseqRawAndExtractOffsetsAndTTs", parseTranseqRawAndExtractOffsetsAndTTs, {transcriptId: tId})),

  // cas ou on génère des peptides non présentes dans la bd :
  [94383,162960].map(tId => testFunction("testParseTranseqRawAndExtractOffsetsAndTTs", parseTranseqRawAndExtractOffsetsAndTTs, {transcriptId: tId}))


]))()