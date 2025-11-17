

import * as ms  from './ms.js'

import {testSuite,functionTestCase}  from './testSuite.js'

import expect from 'expect'


const matchSpeficicMatchCryptic = result =>
  expect(result.res).toMatchObject({
    is_gene_specific: true,
    is_mixed_match: false,
    is_cryptic: true
  })

export const testSpecificityOfPeptide = () => testSuite([
    // NOTE: cas isoform+reference
    functionTestCase(ms, "specificityOfPeptide",[2, 'QSRPSSEEPAQPYCTVTR'], result =>
      expect(result.res)
        .toMatchObject({
          is_gene_specific: true,
          is_mixed_match: false,
          is_cryptic: false
        })
    ),
    functionTestCase(ms, "specificityOfPeptide",[2, 'MNRKDKAQPFHLPYR'], result =>
      expect(result.res)
        .toMatchObject({
          is_gene_specific: true,
          is_mixed_match: false,
          is_cryptic: false
        })
    ),
    functionTestCase(ms, "specificityOfPeptide",[2, 'MAVEDHLKTEEELSEEK'], result =>
      expect(result.res)
        .toMatchObject({
          is_gene_specific: true,
          is_mixed_match: false,
          is_cryptic: false
        })
    ),
    //  FIN cas de cas isoform+reference

    functionTestCase(ms, "specificityOfPeptide",[1, 'PLETNLPKPETNEEDEEEGSMSENK'], result =>
      expect(result.res)
        .toMatchObject({
          is_gene_specific: true,
          is_mixed_match: true,
          is_cryptic: false
        })
    ),
    functionTestCase(ms, "specificityOfPeptide",[2, 'AAVPSGASTGIYEVLELQDNDKTR'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'HLDAGGLR'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'GGGLPAGHELPGPLPVAGAR'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'DRFTCSNCK'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'LCYITLDFEKEMATAASSSSLEK'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'MYYSGFLNSFICSFIHYTITVYYK'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'ICIGGRGVR'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'VQEQESSGEEASDLSPEEREK'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'NQDATVYVGGLNEK'], matchSpeficicMatchCryptic),
    functionTestCase(ms, "specificityOfPeptide",[2, 'ASAESQPRPPGSCNAALLRSCDSSGWK'], matchSpeficicMatchCryptic)
  ])()
