
import {testSuite,functionTestCase}  from './testSuite.js'

import {testStartEndFliping,testPostFlip} from './ipFlipper.test.js'
import {testSpecificityOfPeptide} from './ms.test.js'
import {testSampleTranscript,transeqTestOnExistingTranscripts, validateTTLocGeneration, testParseTranseqRawAndExtractOffsetsAndTTs} from './transeq.test.js'
import {testTTCreationAnnot40, testAllGenomicFuncs,testAllGenomicFuncs2, testKosakFuncs} from './genomicFuncs.test.js'


export const testAll = () => [
  /*
  ...testStartEndFliping(),
  ...testSpecificityOfPeptide(),
  ...transeqTestOnExistingTranscripts(),
  ...testAllGenomicFuncs(),
  ...validateTTLocGeneration(),
  ...testAllGenomicFuncs2(),
  ...testParseTranseqRawAndExtractOffsetsAndTTs(),
  ...testKosakFuncs()
  */
  //...testTTCreationAnnot40()
  ...testAllGenomicFuncs()
]


  //testPostFlip()
  //...testSuite([testSampleTranscript()])()