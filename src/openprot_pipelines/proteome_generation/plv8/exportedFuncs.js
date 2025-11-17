

// =============== polyfils ==============================


if (!String.prototype.padStart) {
    String.prototype.padStart = function padStart(targetLength,padString) {
        targetLength = targetLength>>0; //floor if number or convert non-number to 0;
        padString = String(padString || ' ');
        if (this.length > targetLength) {
            return String(this);
        }
        else {
            targetLength = targetLength-this.length;
            if (targetLength > padString.length) {
                padString += padString.repeat(targetLength/padString.length); //append to original to ensure we are longer than needed
            }
            return padString.slice(0,targetLength) + String(this);
        }
    };
}


// ============ exports ====================================


import {beautifyJson} from './plv8Helpers.js'

export const beautify_json = beautifyJson


import * as flip from './ipFlipper.js'

export const flipIPsForSpeciesPhase1 = flip.flipIPsForSpeciesPhase1
export const flipIPsForSpeciesPhase2 = flip.flipIPsForSpeciesPhase2
export const flipIPsForSpeciesPhase3 = flip.flipIPsForSpeciesPhase3
export const validate_flips = flip.validateFlips
export const assign_same_uniprot = flip.assignSameUniprot
export const flip_ips_start_end = flip.flipIPsStartEnd
export const flip_ips = flip.flip_ips
export const flip_single_ip = flip.flip_single_ip
export const apply_flips = flip.apply_flips
export const get_flip_start_end_instruction = flip.get_flip_start_end_instruction

export const validate_start_end_flips = flip.validateStartEndFlips

export const get_flip_start_end_instruction_pretty = ttId => {
  return beautify_json(flip.get_flip_start_end_instruction(ttId))
}


import * as ms from './ms.js'

export const msTest2 = ms.msTest
export const process_ms_truth_batch = ms.processMSTruthBatch
export const processMSTrutnBatchNG  = ms.processMSTrutnBatchNG

export const specificityOfPeptide = ms.specificityOfPeptide

export const specificityOfPeptide2 = ms.specificityOfPeptide2

export const specificityOfPeptidePretty = (speciesId, peptideSequence) =>
  beautifyJson(ms.specificityOfPeptide(speciesId, peptideSequence))

import * as msTest from './ms.test.js'
export const testSpecificityOfPeptide = msTest.testSpecificityOfPeptide

import {testAll} from './testAll.js'
export const test_all = testAll

import * as flipTests from './ipFlipper.test.js'

export const getFlipInstructionForNonStartEndTT = flipTests.getFlipInstructionForNonStartEndTT

import * as genomicFuncs from './genomicFuncs.js'

export const validateTTSegmentsAgainstTSegments = genomicFuncs.validateTTSegmentsAgainstTSegments
export const alignSeqOnLocations = genomicFuncs.alignSeqOnLocations
export const aug_coordinates = genomicFuncs.augCoordinates
export const getDNASequenceForTranscriptId = genomicFuncs.getDNASequenceForTranscriptId

export const getTranscript = genomicFuncs.getTranscript

export const getDNASequenceForTranscriptTranslationId = genomicFuncs.getDNASequenceForTranscriptTranslationId
export const getDNASeq = genomicFuncs.getDNASeq
export const computeKosaks = genomicFuncs.computeKosaks
export const augStartStopCoordinates = genomicFuncs.augStartStopCoordinates
export const alignProteinSegmentOnDNALocations = genomicFuncs.alignProteinSegmentOnDNALocations
export const computeKosakAndHighEffTis = genomicFuncs.computeKosakAndHighEffTis

import * as utils from './utils.js'

export const gen_ip_accession = utils.genIPAccession

export const gen_ii_accession = utils.genIIAccession

export const exec_process = utils.execProcess

import * as emboss from './emboss.js'

export const emboss_matcher = emboss.matcher


import * as predictionPipeline from './predictionPipeline.js'

export const fixTT2 = predictionPipeline.fixTT2

export const recalc_localizations = predictionPipeline.recalcLocalizations

export const generateTTsFromTranscriptId = predictionPipeline.generateTTsFromTranscriptId

export const insertTranscriptTranslation = predictionPipeline.insertTranscriptTranslation

export const createNewTranscriptTranslations = predictionPipeline.createNewTranscriptTranslations

import * as transeq from './transeq.js'

export const updateTranscriptRawFrames = transeq.updateTranscriptRawFrames

export const transeqWithRaw = transeq.transeqWithRaw

export const parseTranseqRawInTranscript = transeq.parseTranseqRawInTranscript

import * as updateSpeedupColumns from './updateSpeedupColumns.js'

export const locStartEndLength = updateSpeedupColumns.locStartEndLength

export const updateSpeedupColumnsAllPhases = updateSpeedupColumns.updateSpeedupColumnsAllPhases

export const updateSpeedupColumnsPhase1 = updateSpeedupColumns.updateSpeedupColumnsPhase1

export const updateSpeedupColumnsPhase2 = updateSpeedupColumns.updateSpeedupColumnsPhase2

import * as deleteHelpers from './deleteHelpers.js'

export const deleteAnnotation = deleteHelpers.deleteAnnotation

export const deleteMSDatasets = deleteHelpers.deleteMSDatasets

import * as openprotReleaseHelper from './openprotReleaseHelpers.js'

export const speciesAssembliesAndAnnotationsInRelease = openprotReleaseHelper.speciesAssembliesAndAnnotationsInRelease

export const annotationGroupSignatures = openprotReleaseHelper.annotationGroupSignatures

export const precalcCountsForSearchScreen = openprotReleaseHelper.precalcCountsForSearchScreen
export const populateProtTypesInRelease = openprotReleaseHelper.populateProtTypesInRelease
export const populateMSOverviewInRelease = openprotReleaseHelper.populateMSOverviewInRelease
export const populateExperimentForPeptides = openprotReleaseHelper.populateExperimentForPeptides
export const populateProtPeptideReport = openprotReleaseHelper.populateProtPeptideReport

import * as tasks from './tasks.js'

export const restartTasks = tasks.restartTasks
export const pauseTasks = tasks.pauseTasks;
export const updateFastaInputForTasksInDataset = tasks.updateFastaInputForTasksInDataset

export const setMSFasta = tasks.setMSFasta
export const unpauseTasks = tasks.unpauseTasks

export const msOverview = tasks.msOverview
export const msStudyOverview = tasks.msStudyOverview


export const msStudySummary = tasks.msStudySummary
export const msExperimentSummary = tasks.msExperimentSummary
export const msAllStudiesSummary = tasks.msAllStudiesSummary


// ===================

import * as conservation from './conservation.js'
export const getConservationInfo = conservation.getConservationInfo
export const getConservationInfoReciprocal = conservation.getConservationInfoReciprocal
export const conservationParalogHit = conservation.conservationParalogHit
export const conservationParalogHitIso = conservation.conservationParalogHitIso


import * as openprotHelpers from './openprotHelpers.js'
export const getTTAccessionsForProtSeqs = openprotHelpers.getTTAccessionsForProtSeqs
export const getTTAccessionsForProtSeqsAndSpecies = openprotHelpers.getTTAccessionsForProtSeqsAndSpecies


import * as crapDetection from './crapDetection.js'

export const hasOverlapingSegments = crapDetection.hasOverlapingSegments

import * as tis from './tis.js'

export const priceDetailsForProtein = tis.priceDetailsForProtein
