
import expect from 'expect'
import _ from 'lodash'

import {prepareStatement, logger, logTrace, beautifyJson} from './plv8Helpers.js'
import {testSuite,functionTestCase,testCase, testFunction}  from './testSuite.js'
import {
  addCoordinatesRelativeToSequence,
  alignProteinSegmentOnDNALocations,
  getDNASeq,
  rnaOfTTStartRegionsOnT,
  augStartStopCoordinates,
  getDNASequenceForTranscriptTranslationId,
  getDNASequenceForTranscriptId,
  alignTTStartRegionsOnT,
  computeKosakAndHighEffTis
} from './genomicFuncs.js'

import {transeq,transeqWithRaw,splitTranseqFrameKeep29OrLonger} from './transeq.js'


const dumpLocations = l =>
  l.map(([s,e]) => `${s} \t ${e}`).join("\n")

export const testAllGenomicFuncs = () => testSuite([

  testCase("test addCoordinatesRelativeToSequence 1", ()=> {

    expect(addCoordinatesRelativeToSequence([
      [3, 11]
    ])).toEqual([
      {lStart:0,  lEnd:8,  start:3,  end:11}
    ])
  }),

  testCase("test addCoordinatesRelativeToSequence 2", ()=> {

    expect(addCoordinatesRelativeToSequence([
      [5, 10],
      [20, 26],
      [30, 37]
    ])).toEqual([
      {lStart:0,  lEnd:5,  start:5,  end:10},
      {lStart:5,  lEnd:11, start:20, end:26},
      {lStart:11, lEnd:18, start:30, end:37}
    ])
  }),
  testCase("test addCoordinatesRelativeToSequence 3", ()=> {
    expect(addCoordinatesRelativeToSequence([])).toEqual([])
  }),
  testCase("test addCoordinatesRelativeToSequence 4", ()=> {

    expect(addCoordinatesRelativeToSequence([
      [69932555,69932606],
      [69934211,69934244],
      [69934689,69934710],
      [69935925,69935949],
      [69936455,69936479],
      [69936565,69936607],
      [69937120,69937144],
      [69937799,69937823],
      [69939175,69939208],
      [69940020,69940044],
      [69941018,69941060],
      [69942045,69942063],
      [69942535,69942577],
      [69944849,69945004],
      [69946195,69946196]
    ]).map(({lStart, lEnd}) => [lStart, lEnd])).toEqual([
      [0,51],
      [51,84],
      [84,105],
      [105,129],
      [129,153],
      [153,195],
      [195,219],
      [219,243],
      [243,276],
      [276,300],
      [300,342],
      [342,360],
      [360,402],
      [402,557],
      [557,558]
    ])
  }),
  testCase("test Peptide Aligment on RKEEDQATLVEQVK", dynTitleFunc => {

    // prot_seq_id: 111072
    // peptide_sequence_id = 13919
    // ttId: 1882272
    // TT: ENSP00000481697
    // RKEEDQATLVEQVK
    const protInDb = "MGRRSSDTEEESRSKRKKKHRRRSSSSSSSDSRTYSRKKGGRKSRSKSRSWSRDLQPRSHSYDRRRRHRSSSSSSYGSRRKRSRSRSRGRGKSYRVQRSRSKSRTRRSRSRPRLRSHSRSSERSSHRRTRSRSRDRERRKGRDKEKREKEKDKGKDKELHNIKRGESGNIKAGLEHLPPAEQAKARLQLVLEAAAKADEALKAKERNEEEAKRRKEEDQATLVEQVKRVKEIEAIESDSFVQQTFRSSKEVKKSVEPSEVKQATSTSGPASAVADPPSTEKEIDPTSIPTAIKYQDDNSLAHPNLFIEKADAEEKWFKRLIALRQERLMGSPVA"
    const locsInDb = [
      [158122104, 158122297], [158123865, 158123990], [158203071, 158203244], [158298038, 158298074],
      [158354856, 158354907], [158460934, 158461002], [158537091, 158537197], [158543334, 158543486],
      [158544182, 158544274]
    ]
    const peptideToAlign = "RKEEDQATLVEQVK"
    const dnaOrPeptide = "AGAAAGGAGGAAGACCAAGCCACCCTGGTAGAACAAGTAAAA"
    const dnaSeg1 = "AGAAAGGAGGAAG"
    const dnaSeg2 = "ACCAAGCCACCCTGGTAGAACAAGTAAAA"
    const chr = "3"
    const strand = 1

    const dnaOnThisTT = locs =>
      getDNASeq('human/GRCh38.p5/', chr, strand, locs)

    const transeqOnThisTT = dna =>
      transeq(dna, "1",0)["1"]

    const protFromTT = transeqOnThisTT(getDNASequenceForTranscriptTranslationId(1882272)).replace("*","")

    dynTitleFunc(`peptideAlign: ${peptideToAlign} 2 segments, strand ${strand}`)

    expect(protFromTT).toEqual(protInDb)
    expect(transeq(dnaOrPeptide, "1",0)["1"]).toEqual(peptideToAlign)
    expect(dnaSeg1+dnaSeg2).toEqual(dnaOrPeptide)

    expect(dnaOnThisTT([[158460990,158461003]])).toEqual(dnaSeg1)
    expect(dnaOnThisTT([[158537091,158537120]])).toEqual(dnaSeg2)

    const frame = 1

    const alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(protInDb, locsInDb, strand, frame, peptideToAlign, {applyBioPerlFix: true})

    expect(alignedSegmentsOfPeptide).toEqual([[158460990,158461003],[158537091,158537120]])
    expect(transeqOnThisTT(dnaOnThisTT(alignedSegmentsOfPeptide))).toEqual(peptideToAlign)
  }),
  testCase("test Peptide Aligment on LYGDADYLEERHR", dynTitleFunc => {

    const log = logger(true)
    const protInDb = "MKYILVTGGVISGIGKGIIASSVGTILKSCGLHVTSIKIDPYINIDAGTFSPYEHGEVFVLDDGGEVDLDLGNYERFLDIRLTKDNNLTTGKIYQYVINKERKGDYLGKTVQVVPHITDAIQEWVMRQALIPVDEDGLEPQVCVIELGGTVGDIESMPFIEAFRQFQFKVKRENFCNIHVSLVPQPSSTGEQKTKPTQNSVRELRGLGLSPDLVVCRCSNPLDTSVKEKISMFCHVEPEQVICVHDVSSIYRVPLLLEEQGVVDYFLRRLDLPIERQPRKMLMKWKEMADRYDRLLETCSIALVGKYTKFSDSYASVIKALEHSALAINHKLEIKYIDSADLEPITSQEEPVRYHEAWQKLCSAHGVLVPGGFGVRGTEGKIQAIAWARNQKKPFLGVCLGMQLAVVEFSRNVLGWQDANSTEFDPTTSHPVVVDMPEHNPGQMGGTMRLGKRRTLFQTKNSVMRKLYGDADYLEERHRHRFEVNPVWKKCLEEQGLKFVGQDVEGERMEIVELEDHPFFVGVQYHPEFLSRPIKPSPPYFGLLLASVGRLSHYLQKGCRLSPRDTYSDRSGSSSPDSEITELKFPSINHD"
    const locsInDb = [[40983290, 40983455], [40984820, 40984990], [40987371, 40987471], [40988593, 40988709], [40991164, 40991247], [40991764, 40991844], [40995916, 40996067], [40997393, 40997525], [41001028, 41001116], [41002159, 41002253], [41003113, 41003175], [41006050, 41006093], [41007448, 41007544], [41008658, 41008713], [41008793, 41008889], [41009444, 41009588], [41010160, 41010244]]
      //[[41008680, 41008714], [41008794, 41008799]]
    const peptideToAlign = "LYGDADYLEERHR"
    const chr = "1"
    const strand = 1

    // peptide 287098
    // ttId 749774

    const dnaOnThisTT = locs =>
      getDNASeq('human/GRCh38.p5/', chr, strand, locs)

    const transeqOnThisTT = dna =>
      transeq(dna, "1",0)["1"]

    const frame = 1

    const alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(protInDb, locsInDb, strand, frame, peptideToAlign, {applyBioPerlFix: true})

    dynTitleFunc(`peptideAlign: ${peptideToAlign}, on ${alignedSegmentsOfPeptide.length} exons, strand ${strand}`)

    expect(transeqOnThisTT(dnaOnThisTT(alignedSegmentsOfPeptide))).toEqual(peptideToAlign)
  }),
  testCase("test Peptide Aligment on QGHGGEVISAVFDR", dynTitleFunc => {

    const log = logger(true)
    const protInDb = "MKLEAQDPRNTTSTCIATVVGLTGARLRLRLDGSDNKNDFWRLVDSAEIQPIGNCEKNGGMLQPPLGFRLNASSWPMFLLKTLNGAEMAPIRIFHKEPPSPSHNFFKMGMKLEAVDRKNPHFICPATIGEVRGSEVLVTFDGWRGAFDYWCRFDSRDIFPVGWCSLTGDNLQPPGTKVVIPKNPYPASDVNTEKPSIHSSTKTVLEHQPGQRGRKPGKKRGRTPKTLISHPISAPSKTAEPLKFPKKRGPKPGSKRKPRTLLNPPPASPTTSTPEPDTSTVPQDAATIPSSAMQAPTVCIYLNKNGSTGPHLDKKKVQQLPDHFGPARASVVLQQAVQACIDCAYHQKTVFSFLKQGHGGEVISAVFDREQHTLNLPAVNSITYVLRFLEKLCHNLRSDNLFGNQPFTQTHLSLTAIEYSHSHDRYLPGETFVLGNSLARSLEPHSDSMDSASNPTNLVSTSQRHRPLLSSCGLPPSTASAVRRLCSRGVLKGSNERRDMESFWKLNRSPGSDRYLESRDASRLSGRDPSSWTVEDVMQFVREADPQLGPHADLFRKHEIDGKALLLLRSDMMMKYMGLKLGPALKLSYHIDRLKQGKF"
    const locsInDb = [
      [41142877, 41143075],
      [41116921, 41117009],
      [41113282, 41113525], [41075218, 41075450], [41070594, 41070720], [41048689, 41048889], [41046406, 41046597], [41037361, 41037540], [41033982, 41034047], [41028583, 41028725],
      [41028193, 41028318]]
    const peptideToAlign = "QGHGGEVISAVFDR"
    const chr = "1"
    const strand = -1
    const frame = 1

    // peptide 287098
    // ttId 749774

    const dnaOnThisTT = locs =>
      getDNASeq('human/GRCh38.p5/', chr, strand, locs)

    const transeqOnThisTT = dna =>
      transeq(dna, "1",0)["1"]

    const alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(protInDb, locsInDb, strand, frame, peptideToAlign, {applyBioPerlFix: true})

    dynTitleFunc(`peptideAlign: ${peptideToAlign}, on ${alignedSegmentsOfPeptide.length} exons, strand ${strand}`)

    expect(transeqOnThisTT(dnaOnThisTT(alignedSegmentsOfPeptide))).toEqual(peptideToAlign)
  }),
  testCase("test Peptide Aligment on LQNPSESSEPIPLESREEYMNGMNR", dynTitleFunc => {

    const log = logger(true)
    const protInDb = "MRLLILTCLVAVALARPKLPLRYPERLQNPSESSEPIPLESREEYMNGMNRQRNILREKQTDEIKDTRNESTQNCVVAEPEKMESSISSSSEEMSLSKCAEQFCRLNEYNQLQLQAAHAQEQIRRMNENSHVQVPFQQLNQLAAYPYAVWYYPQIMQYVPFPPFSDISNPTAHENYEKNNVMLQW"
    const locsInDb = [[69932555, 69932605], [69934211, 69934243], [69934689, 69934709], [69935925, 69935948], [69936455, 69936478], [69936565, 69936606], [69937120, 69937143], [69937799, 69937822], [69939175, 69939207], [69940020, 69940043], [69941018, 69941059], [69942045, 69942062], [69942535, 69942576], [69944849, 69945003], [69946195, 69946195]]
    const peptideToAlign = "LQNPSESSEPIPLESREEYMNGMNR"
    const chr = "4"
    const strand = 1
    const frame = 1

    // peptide 282025
    // ttId 897150

    const dnaOnThisTT = locs =>
      getDNASeq('human/GRCh38.p5/', chr, strand, locs)

    const transeqOnThisTT = dna =>
      transeq(dna, "1",0)["1"]


    const alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(protInDb, locsInDb, strand, frame, peptideToAlign, {applyBioPerlFix: true})

    dynTitleFunc(`peptideAlign: ${peptideToAlign}, on ${alignedSegmentsOfPeptide.length} exons, strand ${strand}`)

    expect(transeqOnThisTT(dnaOnThisTT(alignedSegmentsOfPeptide))).toEqual(peptideToAlign)
  }),
  testCase("test Peptide Aligment on AFMCRFGDVLHFLYK", dynTitleFunc => {

    // aligné sur plusieurs exons, strand -1

    const log = logger(true)
    const protInDb = "MSCESSMVLGYWDIRGLAHAIRLLLEFTDTSYEEKRYTCGEAPDYDRSQWLDVKFKLDLDFPNLPYLLDGKNKITQSNAILRYIARKHNMCGETEEEKIRVDIIENQVMDFRTQLIRLCYSSDHEKLKPQYLEELPGQLKQFSMFLGKFSWFAGEKLTFVDFLTYDILDQNRIFDPKCLDEFPNLKAFMCRFGDVLHFLYKTLTAPLGPADP"
    const locsInDb = [[109740239, 109740286], [109739832, 109739907], [109739428, 109739492], [109738284, 109738365], [109738090, 109738190], [109737655, 109737750], [109737459, 109737566], [109737448, 109737456], [109737440, 109737445], [109737433, 109737438], [109737429, 109737431], [109737416, 109737427], [109737397, 109737414], [109737393, 109737395], [109737386, 109737391]]
    const peptideToAlign = "AFMCRFGDVLHFLYK"
    const chr = "1"
    const strand = -1
    const frame = 1

    // peptide 970818
    // ttId 2039239

    const dnaOnThisTT = locs =>
      getDNASeq('human/GRCh38.p5/', chr, strand, locs)

    const transeqOnThisTT = dna =>
      transeq(dna, "1",0)["1"]

    const alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(protInDb, locsInDb, strand, frame, peptideToAlign, {applyBioPerlFix: true})

    dynTitleFunc(`peptideAlign: ${peptideToAlign}, on ${alignedSegmentsOfPeptide.length} exons, strand ${strand}`)

    expect(transeqOnThisTT(dnaOnThisTT(alignedSegmentsOfPeptide))).toEqual(peptideToAlign)
  }),
  testCase("test generate TT locations from transcript 296899", dynTitleFunc => {

    const log = logger(true)
    const transcriptId = 296899 //getDNASequenceForTranscriptId(transcriptId)
    const tSegments = [[22928076, 22928105], [22931995, 22932043], [22959069, 22959137], [22959398, 22959573], [22959860, 22959926], [22960937, 22961028], [22961938, 22962077], [22968305, 22968488], [22981339, 22981491], [22981594, 22981607]]
    const expectedTTSegments = [[22959104, 22959137], [22959398, 22959573], [22959860, 22959868]]
    const strand = 1
    const chr = "10"
    const knownProtOfThisT = "MNSVIAQLAPEEEVVIHEFASLCLANMSAEYTSKVQIFEHGGLEPLIRLLSSPDPDVKKNSMECIYNLVQEI"
    const tDNA = getDNASeq('human/GRCh38.p5/', chr, strand, tSegments, true)
    const rsr = transeqWithRaw(tDNA, "F", 0)
    const tseqRes = rsr.results
    const allOfTranscriptToProteinSeq = tseqRes["1"]
    const prots = splitTranseqFrameKeep29OrLonger(allOfTranscriptToProteinSeq)
    const frame = 1

    expect(prots).toEqual([knownProtOfThisT])

    const ttLocations = alignProteinSegmentOnDNALocations(
      allOfTranscriptToProteinSeq,
      tSegments,
      strand,
      frame,
      prots[0],
      {applyBioPerlFix: true, addStopCodon: true}
    )

    dynTitleFunc(`tt location gen on tt:II_794199, frame:1, strand:${strand}, chr:${chr}, ass:human/GRCh38.p5/ location count: (t:${tSegments.length},tt:${expectedTTSegments.length}))`)

    expect(ttLocations).toEqual(
      expectedTTSegments.map(([s,e]) => [s, e+1]) // bioperl "fix"
    )
  }),
  //,testCase("test generate TT locations from transcript 467964", () => {})

  testCase("test generate TT locations from transcript MouseTranscript", dynTitleFunc => {

    const log = logger(true)
    const tSegments = [[46842282,46843789],[46841747,46841880],[46835126,46836150],[46832555,46832762],[46827342,46827511],[46826092,46826280],[46820522,46820642],[46819064,46819432],[46818062,46818142],[46811985,46812175],[46807543,46810110]]
    const expectedTTSegments = []
    const strand = -1
    const chr = "1"
    const knownProtOfThisT = "MFERHSVVKTLWSWSELSHLTGSIHVPLPCIAVSDRQQTLY"
    const tDNA = getDNASeq('mouse/GRCm38/', chr, strand, tSegments, true)
    const rsr = transeqWithRaw(tDNA, "F", 0)
    const tseqRes = rsr.results
    const allOfTranscriptToProteinSeq = tseqRes["3"]
    const prots = splitTranseqFrameKeep29OrLonger(allOfTranscriptToProteinSeq)
    const frame = 1

    expect(prots).toContain(knownProtOfThisT)

    const ttLocations = alignProteinSegmentOnDNALocations(
      allOfTranscriptToProteinSeq,
      tSegments,
      strand,
      frame,
      prots[0],
      {applyBioPerlFix: true, addStopCodon: true}
    )

    //dynTitleFunc(`tt location gen on tt:II_794199, frame:1, strand:${strand}, chr:${chr}, ass:human/GRCh38.p5/ location count: (t:${tSegments.length},tt:${expectedTTSegments.length}))`)

    expect(ttLocations).toEqual(
      expectedTTSegments.map(([s,e]) => [s, e+1]) // bioperl "fix"
    )
  })
])()

const validateTTSegmentsAgainstProtSeq = (ttWithProteinSeq) => {

  const rsr2 = transeqWithRaw(
    getDNASequenceForTranscriptTranslationId(ttWithProteinSeq.transcript_translation_id),
    "F", ttWithProteinSeq.location_chr == "MT" ? 2 : 0
  )

  expect(rsr2.results["1"]).toEqual(ttWithProteinSeq.sequence+"*")

  //const log = logger(true)
  //log.message(`TT ${ttWithProteinSeq.accession} locations agree with it's protein_seq`)
}
const testSingleTTCreation = ({transcriptTranslationId}, dynTitleFunc) => {

  const applyBioPerlFix = true
  const log = logger(true)
  const tt = plv8.execute(`
    select *
    from transcript_translation tt
    join protein_seq p on p.protein_seq_id = tt.protein_seq_id
    where tt.transcript_translation_id = $1`,
    transcriptTranslationId
  )[0]

  let expectedTTSegments = tt.segments

  if(applyBioPerlFix) {
    expectedTTSegments = expectedTTSegments.map(([s, e]) => [s, e+1]) // bioperl "fix"
  }

  const t = plv8.execute("select * from transcript t where t.transcript_id = $1",tt.transcript_id)[0]

  const transcriptId = t.transcript_id

  const tDNA = getDNASequenceForTranscriptId(transcriptId)
  const rsr = transeqWithRaw(tDNA, "6", t.location_chr == "MT" ? 2 : 0)
  const tseqRes = rsr.results
  const allOfTranscriptToProteinSeq = tseqRes[""+tt.frame]
  const prots = splitTranseqFrameKeep29OrLonger(allOfTranscriptToProteinSeq)

  const xCount = (allOfTranscriptToProteinSeq.match(/X/g) || []).length;
  const sCount = (allOfTranscriptToProteinSeq.match(/\*/g) || []).length;

  const otherTTs = plv8.execute("select count(*) as cnt from transcript_translation tt where tt.transcript_id = $1",tt.transcript_id)[0]

  dynTitleFunc(`tt location gen on tt:${tt.accession}, frame:${tt.frame}, strand:${t.strand}, chr:${t.location_chr}, ass:${t.sequences_path} location count: (t:${t.segments.length},tt:${tt.segments.length})) Xcount:${xCount} *count:${sCount} otherTTS:${otherTTs.cnt} ttlocs:[${expectedTTSegments.map(s => JSON.stringify(s))}]`)


  log.message("m1")

  validateTTSegmentsAgainstProtSeq(tt)

  log.message("m2")

  expect(prots).toContain(tt.sequence)

  log.message("m3")
  const ttLocations = alignProteinSegmentOnDNALocations(
    allOfTranscriptToProteinSeq,
    t.segments,
    t.strand,
    tt.frame,
    tt.sequence,
    {addStopCodon: true, applyBioPerlFix}
  )

  log.message("m4")

  expect(ttLocations).toEqual(expectedTTSegments)

}

const _S = sequence => sequence.replace(/\s+/g, "");
const deppTTGenTest = () =>   testCase("validate aligment 1", (dynTitleFunc)=> {

    const tAccession = 'NM_001282650.1'
    const protAccession = 'NP_001269579.1'
    const frame = "2"

    const tDNA= _S(`
          ATCGGGGGATGATCTGGAAAGCGCGATCAGTGAAGCGGACGAACGGCAGGATAAGGCGGGTCTAGTGACA
          GGAATGGGCCGATGAAGCTCTGTAGGGATGGTGGGTAGGCCGATCGGGCCGTGTCCCCGGCCTCCCGATC
          CGACGGAATTTGGAAATCCCGGGGCTATTCATACATTGAGCTTTTAGGAGCGGAGGAGAAAAGCCACCAC
          CCTGACGATCCCGGCTCTCGCTCCACCTTCACTCAGGTGGCCCGGCAGCGGAAGTGACGAACGCGGAAGT
          GGTTTTTCTGTTGCCGAGGGGACGGGCCGGGCAGATGCCAACATGGCAGCGGTTGGGGCTGGTGGTTCCA
          CCGCGGCGCCCGGGCCAGGGGCGGTTTCCGCGGGTGCATTGGAGCCGGGGACCGCCAGTGCGGGTGAGAC
          AGTCTGCCCGAGCAGTCGCATGGGAGGCGGAGCTCACAGGCGCCTGAAGTACATATCCCTAGCTGTGCTG
          GTGGTCCAGAATGCCTCCCTCATCCTCAGCATCCGCTACGCCCGCACGTTGCCAGGGGACCGCTTCTTTG
          CCACCACTGCTGTGGTCATGGCGGAAGTGCTCAAAGGTCTCACCTGCCTGCTGCTGCTCTTCGCACAGAA
          GAGGGGTAACGTGAAGCACCTGGTTCTCTTCCTCCATGAGGCTGTCCTGGTGCAGTATGTGGACACGCTC
          AAGCTCGCAGTGCCCTCTCTCATCTACACCTTGCAGAATAACCTCCAGTATGTTGCCATCTCTAACCTAC
          CAGCTGCCACTTTCCAGGTGACATACCAGCTGAAGATCCTGACCACAGCGCTGTTCTCCGTGCTCATGCT
          GAATCGCAGCCTTTCCCGGCTGCAGTGGGCCTCCCTGCTGCTCCTCTTCACTGGCGTCGCCATTGTCCAG
          GCACAGCAAGCCGGTGGGGGAGGCCCACGGCCACTGGATCAGAACCCTGGGGCAGGCCTGGCAGCCGTCG
          TGGCCTCCTGTCTCTCCTCCGGCTTCGCAGGTGTCTACTTTGAGAAGATCCTCAAAGGCAGCTCAGGCTC
          CGTGTGGCTGCGCAACCTGCAACTGGGCCTCTTCGGCACAGCACTGGGCCTGGTGGGGCTCTGGTGGGCT
          GAGGGTACCGCCGTGGCCACCCGTGGTTTCTTTTTTGGGTACACACCTGCTGTCTGGGGCGTGGTGCTCA
          ACCAGGCCTTCGGCGGGCTACTGGTGGCTGTGGTTGTCAAGTACGCTGACAATATCCTCAAGGGCTTTGC
          CACCTCCCTGTCCATTGTGCTGTCCACTGTTGCCTCCATTCGCCTCTTTGGCTTCCACGTGGACCCATTA
          TTTGCCCTTGGCGCTGGACTCGTCATTGGTGCTGTCTACCTCTACAGCCTTCCCCGAGGTGCAGCCAAAG
          CCATAGCCTCTGCCTCTGCCTCCGCCTCCGGGCCCTGCGTTCACCAGCAGCCTCCCGGGCAGCCACCACC
          ACCGCAGCTGTCTTCCCACCGTGGAGACCTCATCACGGAGCCCTTTCTGCCAAAGTCAGTGCTGGTGAAG
          TGAGGGCTGGCAGCAATGGGGGGACACAAGGGAGGGGGACTGGGGTGGAGGGTGTTGGGCATCTGCAGGA
          CCCAAGTCGCCACCCTCCGGGGCCTGGCTCCTCTGGGTTTGGGAGATGGTCTTTTCTCCCAGGTCACTGA
          GACTTCTGGAGGGGTGTGGGACTAGAGCTGGGTGTCACGTGAACCCTTCCTGGTAGGGTGACCCCCTTCC
          CCTGGAGGGGGTTTTAGAGCTGCCGCCTCTGCTCCCTCTAACCTCTTTGGAGGCAGGGTTGGGGGTATTG
          TCATTCAAGGCCTTTTTTTTGTCTGCTCCCTCCCCGACCCTGTGCCCTCTTCTGGAGGTTTCTCGTCTGG
          GAGAGTCCCTCCCAGCAGTCCCTCCACCTCCATAAGGACACACTGGACAAAACTCCCGCAGCTCTTCAGG
          AATGACCGATGCCTACCTGTGGGGTTCAGTTGCCCATAGTTTGAGGCCTTCTCTCCTCCCTTACCACCGC
          TCTGGATCATGTTACTAGTTCCGTCTTTTGTGTGGCCTTGGGCCAGCTTCCTTGATACCTTGAAGATGGG
          CTTCTTGTGAGTCCCCAGGGAGAAAGGGACAAGAGCTAAGATTTTTGCATCAGCCCTTCTGGCAGAAGGT
          GTGGTAGGGGCCATTTGTTTTTTTTAGTGGACTTGGGATTTGTGGTGTAATCATATCATTAATGATCCAG
          GGTGTGGGAAAAATGGAGGTCCTTGAAGTGGCTGAATCTCATTGTATTTAAGACACTGTCAGTTGCCAGA
          TGTAGGCTTATTTTTGGAGATGTCTAGGAGAGGAAAAAGCTACCAATCATACTCTTGATATCCGTCTGGC
          TGTGTGAGGCACCCCTACCTCATGGGGGTGTCTTGGGATTGATGAACTGTGGAACCTGCCTCCTGCGCTC
          CCCAAAGCTTATTAACCCCTTAACTGTATCGGGGCGGGGTGTGTGTGTGCATGGAAGATGCCTGGGCTGT
          CTTTGCTATATGTAAATAGAGCCATTGGATCTTTATTTTTGATTAATTTGTTCTGATTTTTTGGTTTGTT
          TTTTAAGGAACTGTAATGAACAAATGTCAGGATATCCAATGCCAAATAAAGATGTTGTATTTATTTAG`)

    const t = plv8.execute("select * from transcript t where t.accession = $1",tAccession)[0]

    if(!t) {
      throw `${tAccession} not found in db`
    }

    expect(getDNASequenceForTranscriptId(t.transcript_id)).toEqual(tDNA)

    const protSeq = _S(`
          MAAVGAGGSTAAPGPGAVSAGALEPGTASAGETVCPSSRMGGGAHRRLKYISLAVLVVQNASLILSIRYA
          RTLPGDRFFATTAVVMAEVLKGLTCLLLLFAQKRGNVKHLVLFLHEAVLVQYVDTLKLAVPSLIYTLQNN
          LQYVAISNLPAATFQVTYQLKILTTALFSVLMLNRSLSRLQWASLLLLFTGVAIVQAQQAGGGGPRPLDQ
          NPGAGLAAVVASCLSSGFAGVYFEKILKGSSGSVWLRNLQLGLFGTALGLVGLWWAEGTAVATRGFFFGY
          TPAVWGVVLNQAFGGLLVAVVVKYADNILKGFATSLSIVLSTVASIRLFGFHVDPLFALGAGLVIGAVYL
          YSLPRGAAKAIASASASASGPCVHQQPPGQPPPPQLSSHRGDLITEPFLPKSVLVK`)


    const ttDNA = _S(`
          ATGGCAGCGGTTGGGGCTGGTGGTTCCACCGCGGCGCCCGGGCCAGGGGCGGTTTCCGCGGGTGCATTGG
          AGCCGGGGACCGCCAGTGCGGGTGAGACAGTCTGCCCGAGCAGTCGCATGGGAGGCGGAGCTCACAGGCG
          CCTGAAGTACATATCCCTAGCTGTGCTGGTGGTCCAGAATGCCTCCCTCATCCTCAGCATCCGCTACGCC
          CGCACGTTGCCAGGGGACCGCTTCTTTGCCACCACTGCTGTGGTCATGGCGGAAGTGCTCAAAGGTCTCA
          CCTGCCTGCTGCTGCTCTTCGCACAGAAGAGGGGTAACGTGAAGCACCTGGTTCTCTTCCTCCATGAGGC
          TGTCCTGGTGCAGTATGTGGACACGCTCAAGCTCGCAGTGCCCTCTCTCATCTACACCTTGCAGAATAAC
          CTCCAGTATGTTGCCATCTCTAACCTACCAGCTGCCACTTTCCAGGTGACATACCAGCTGAAGATCCTGA
          CCACAGCGCTGTTCTCCGTGCTCATGCTGAATCGCAGCCTTTCCCGGCTGCAGTGGGCCTCCCTGCTGCT
          CCTCTTCACTGGCGTCGCCATTGTCCAGGCACAGCAAGCCGGTGGGGGAGGCCCACGGCCACTGGATCAG
          AACCCTGGGGCAGGCCTGGCAGCCGTCGTGGCCTCCTGTCTCTCCTCCGGCTTCGCAGGTGTCTACTTTG
          AGAAGATCCTCAAAGGCAGCTCAGGCTCCGTGTGGCTGCGCAACCTGCAACTGGGCCTCTTCGGCACAGC
          ACTGGGCCTGGTGGGGCTCTGGTGGGCTGAGGGTACCGCCGTGGCCACCCGTGGTTTCTTTTTTGGGTAC
          ACACCTGCTGTCTGGGGCGTGGTGCTCAACCAGGCCTTCGGCGGGCTACTGGTGGCTGTGGTTGTCAAGT
          ACGCTGACAATATCCTCAAGGGCTTTGCCACCTCCCTGTCCATTGTGCTGTCCACTGTTGCCTCCATTCG
          CCTCTTTGGCTTCCACGTGGACCCATTATTTGCCCTTGGCGCTGGACTCGTCATTGGTGCTGTCTACCTC
          TACAGCCTTCCCCGAGGTGCAGCCAAAGCCATAGCCTCTGCCTCTGCCTCCGCCTCCGGGCCCTGCGTTC
          ACCAGCAGCCTCCCGGGCAGCCACCACCACCGCAGCTGTCTTCCCACCGTGGAGACCTCATCACGGAGCC
          CTTTCTGCCAAAGTCAGTGCTGGTGAAGTGA
    `)

    const tts = plv8.execute(`
      select *
      from transcript_translation tt
      join protein_seq p on p.protein_seq_id = tt.protein_seq_id
      where tt.accession = $1`,
      protAccession
    )
    const log = logger(true)

    expect(tts).toHaveLength(1)

    const tt = tts[0]

    dynTitleFunc(`"deep" location gen on tt:${tt.accession}, frame:${tt.frame}, strand:${t.strand}, chr:${t.location_chr}`)

    if(!tt) {
      throw `protSeq ${protAccession} not found in db`
    }

    expect(tt.sequence).toEqual(protSeq)

    expect(getDNASequenceForTranscriptTranslationId(tt.transcript_translation_id)).toEqual(ttDNA)

    validateTTSegmentsAgainstProtSeq(tt)

    const applyBioPerlFix = true

    const rsr = transeqWithRaw(tDNA, "6", t.location_chr == "MT" ? 2 : 0)

    log.message("m1")
    log.message(rsr.results["2"])

    const ttLocations = alignProteinSegmentOnDNALocations(
      rsr.results[frame], //protSeq,
      t.segments,
      t.strand,
      tt.frame,
      tt.sequence,
      {applyBioPerlFix, addStopCodon: false}
    )

    expect(getDNASeq(t.sequences_path, tt.contig_accession, tt.strand, ttLocations)).toEqual(ttDNA)

    //log.message(dumpLocations(ttLocations))

    let expectedTTSegments = tt.segments

    if(applyBioPerlFix) {
      expectedTTSegments = expectedTTSegments.map(([s, e]) => [s, e+1]) // bioperl "fix"
    }

    expect(ttLocations).toEqual(expectedTTSegments)

  })

const stripDetailedDiffInErrorMessage = msg => {

  if(!msg) {
    return
  }

  msg = ""+msg

  const idx = msg.indexOf("Difference:")

  return idx == -1 ? msg : msg.substring(0, idx)
}

export const testAllGenomicFuncs2 = () => testSuite([


  //strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1335868
  },stripDetailedDiffInErrorMessage),
  //strand 1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1728116
  },stripDetailedDiffInErrorMessage),
  //strand 1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1728114
  },stripDetailedDiffInErrorMessage),
  //strand 1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1728115
  },stripDetailedDiffInErrorMessage),
  // strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1256126
  },stripDetailedDiffInErrorMessage),
  // strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1256127
  },stripDetailedDiffInErrorMessage),
  // strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1256128
  },stripDetailedDiffInErrorMessage),
  // strand -1
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 1256129
  },stripDetailedDiffInErrorMessage),

  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 914793
  },stripDetailedDiffInErrorMessage),
  testFunction("testSingleTTCreation", testSingleTTCreation, {
    transcriptTranslationId: 914794
  },stripDetailedDiffInErrorMessage)


  //testFunction("testSingleTTCreation", testSingleTTCreation, {transcriptTranslationId: 1328906},stripDetailedDiffInErrorMessage)
  //select validateTTLocGeneration(96654)
])()


const testAlignTTStartRegionsOnT = ({transcriptTranslationId}, dynTitleFunc) => {

  const log = logger(true)

  const tAndTTAndProt = prepareStatement(`
    SELECT
      t.segments as t_segments,
      tt.segments  as tt_segments,
      tt.transcript_translation_id,
      t.transcript_id,
      tt.strand,
      tt.frame,
      t.transeq_raw,
      t.transeq_frame1,
      t.transeq_frame2,
      t.transeq_frame3,
      t.sequences_path,
      tt.as_kosak_motif,
      tt.high_eff_tis_motif,
      t.location_chr,
      t.contig_accession,
      ps.sequence
    from transcript_translation tt
    join transcript t on t.transcript_id = tt.transcript_id
    join protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
    where tt.transcript_translation_id = $1
  `).call([transcriptTranslationId])[0]


  const [r1, r2, r3] = alignTTStartRegionsOnT(
    tAndTTAndProt.t_segments,
    tAndTTAndProt.tt_segments,
    tAndTTAndProt.strand,
    [[-3,4], [-6, 5], [0,3]]
  )


  const stt = getDNASequenceForTranscriptTranslationId(transcriptTranslationId)

  dynTitleFunc(`test rnaOfTTStartRegionsOnT strand ${tAndTTAndProt.strand}, ttId: ${transcriptTranslationId}`)

  //log.o([r1, r2, r3, stt, tAndTTAndProt.strand])

  const rs = rnaOfTTStartRegionsOnT(
    tAndTTAndProt.t_segments,
    tAndTTAndProt.tt_segments,
    tAndTTAndProt.strand,
    tAndTTAndProt.sequences_path,
    tAndTTAndProt.location_chr,
    [[-3,4], [-6, 5], [0, 3]]
  )

  const [isKosak, isHFTis] = computeKosakAndHighEffTis(
    tAndTTAndProt.t_segments,
    tAndTTAndProt.tt_segments,
    tAndTTAndProt.strand,
    tAndTTAndProt.sequences_path,
    tAndTTAndProt.location_chr
  )

  expect(isKosak).toEqual(tAndTTAndProt.as_kosak_motif)
  expect(isHFTis).toEqual(tAndTTAndProt.high_eff_tis_motif)
}




export const testKosakFuncs = () => testSuite(_.flatten([

 testCase("test findStartOffsetOfTTinT 1", ()=> {

    const tSegs =  [[10, 100], [200, 220]]
    const ttSegs = [[15, 100], [200, 202]]
    const strand = 1

    expect(augStartStopCoordinates(tSegs, ttSegs, strand, false)[0]).toEqual(5)
  }),
  testCase("test findStartOffsetOfTTinT 2", ()=> {

    const tSegs =  [[200, 220], [10, 100]]
    const ttSegs = [[200, 210], [15, 100]]
    const strand = -1

    expect(augStartStopCoordinates(tSegs, ttSegs, strand, false)[0]).toEqual(10)
  }),

  testCase("test findStartOffsetOfTTinT 3", ()=> {

    const tSegs =  [[20566445, 20567255], [20567669, 20567742], [20567884, 20567996], [20574379, 20574474], [20582956, 20583018], [20589810, 20589866], [20590966, 20591019], [20591617, 20591680], [20592334, 20592403], [20596149, 20596239], [20597014, 20597118], [20598650, 20598752], [20599450, 20599564], [20601704, 20601932], [20605034, 20605104], [20615792, 20615878], [20625749, 20625848], [20631015, 20631101], [20638331, 20638517], [20641289, 20641397], [20643454, 20643604], [20644842, 20644957], [20653875, 20653927], [20656364, 20656429], [20663497, 20663603], [20670972, 20671038], [20690704, 20690814], [20691053, 20691436]]
    const ttSegs = [[20670991, 20671038], [20690704, 20690748]]
    const strand = 1

    const s = augStartStopCoordinates(tSegs, ttSegs, strand, true)[0]

    //const log = logger(true)
    //log.o(["qqqqqq", s])

    expect(s).toBeGreaterThan(0)
    expect(s).toEqual(3198)
  }),

  // Kosak true and HFTis true
  [1143213,
   1165768,
   1165758,
   1285111,
   952976
  ].map(transcriptTranslationId => testFunction("testKosak", testAlignTTStartRegionsOnT, {transcriptTranslationId})),

  // Kosak true and HFTis false
 [1800224,
  2308233,
  2400972,
  2401052,
  2402072
 ].map(transcriptTranslationId => testFunction("testKosak", testAlignTTStartRegionsOnT, {transcriptTranslationId})),

   // not kosak and no HFTis

  [2401147,
   2401197,
   2401246,
   2401253,
   2401391,
   2401415,
   2401425
  ].map(transcriptTranslationId => testFunction("testKosak", testAlignTTStartRegionsOnT, {transcriptTranslationId}))


  //testFunction("testKosak", testAlignTTStartRegionsOnT, {transcriptTranslationId:2401246})

]))()



export const testTTCreationAnnot40 = () => testSuite([



  testFunction("testSingleTTCreation",
    testSingleTTCreation,
    {transcriptTranslationId: 1780571},
    stripDetailedDiffInErrorMessage
  )

])()