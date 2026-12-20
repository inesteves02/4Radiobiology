<?php

// use LDAP\Result;

require_once 'db.php';

header('Content-Type: application/json'); 

// Prefer the precise per-model link (treatmentplan.idStudiedModel); fall back to the old
// idEndpoint lookup when the link isn't populated yet (before the migration is run).
$idStudiedModel = isset($_GET['idStudiedModel']) && $_GET['idStudiedModel'] !== '' ? $_GET['idStudiedModel'] : null;
$idEndpoint     = isset($_GET['idEndpoint'])     && $_GET['idEndpoint']     !== '' ? $_GET['idEndpoint']     : null;


$sql = "
    SELECT 
        tp.idDoseDistribution, tp.idEndpoint, tp.idFollowUp , tp.idIGRTImaging , tp.idInstitutionInformation , tp.idPatientGroup , tp.idPlanningImaging , tp.idPrescription , tp.idRefModality , tp.idRefPlanningSystem , tp.idRefTechnique , tp.idTreatmentPlan , tp.idTumor,
        tp.beamCollimatorDirection, tp.couchDirection, tp.accessories_String, tp.energy, tp.energy_String, tp.field_String, tp.immobilizationSystem, tp.treatmentUnit, tp.versionTPS,
        fu.duration_Year, fu.periodicity, fu.objectiveAssessment, fu.subjectiveAssessment, fu.timeModelEndpoint, fu.endpointDescription, fu.comments AS followUp_comments,
        p.volume, p.meanTotalDose_Gy , p.meanTotalDose_String , p.totalDoseRange , p.totalDoseStandardDeviation , p.fractionPerWeek , p.numberFractionPerDay , p.dosePerFraction , p.overallTreatmentTime , p.comments AS prescription_comments,
        t.location , t.subLocation , t.stageTumorTNM , t.cancerStageAJCC , t.gtvVolume_cm3 , t.ctvVolume_cm3 , t.ptvVolume_cm3 , t.histologicFinding, 
        rt.technique, rt.language AS language_technique, rt.nameTechnique, 
        rm.modality, rm.meanEnergy, rm.language AS language_modality, 
        rps.planningSystem, rps.manufacture, rps.language AS language_RPS,
        dd.idRefDoseAlgorithm, dd.physicalToBiological, dd.referenceFraction_Gy, dd.alphaBetaTreatmentConversion_Gy, dd.heterogeneityCorrection, dd.calculationGrid_mm3,
        re.nameExams, re.nameexams_String,
        ri_Planning.type AS planning_type, ri_Planning.language AS planning_Language,
        ri_IGRT.type AS IGRT_type, ri_IGRT.language AS IGRT_Language,
        smodel.parameter1ConfInterval95min, smodel.parameter1ConfInterval95max , smodel.parameter1ConfInterval68min , smodel.parameter1ConfInterval68max , smodel.parameter2ConfInterval95min , smodel.parameter2ConfInterval95max , smodel.parameter2ConfInterval68min , smodel.parameter2ConfInterval68max , smodel.parameter3ConfInterval95min , smodel.parameter3ConfInterval95max , smodel.parameter3ConfInterval68min , smodel.parameter3ConfInterval68max,
        smodel.parameter4ConfInterval95min,smodel.parameter4ConfInterval95max,smodel.parameter4ConfInterval68min,smodel.parameter4ConfInterval68max, smodel.parameter5ConfInterval95min, smodel.parameter5ConfInterval95max, smodel.parameter5ConfInterval68min, smodel.parameter5ConfInterval68max,  smodel.auc, smodel.aic,

        rtu.typeTumor, rda.nameAlgorithm, 
      
        pg.numberPopulation, pg.fractionFemale , pg.fractionMale , pg.ageMean , pg.ageRangeMin , pg.ageRangeMax , pg.otherTreatments, pg.chemotherapy, pg.karnofskyScore_percentage, pg.clinicalHistory, pg.comments AS patientGroup_comments
    
    FROM treatmentplan tp
    LEFT JOIN followup fu ON fu.idFollowUp = tp.idFollowUp
    LEFT JOIN prescription p ON p.idPrescription = tp.idPrescription
    LEFT JOIN tumor t ON t.idTumor = tp.idTumor

    LEFT JOIN ref_imaging ri_Planning ON ri_Planning.idRefImaging = tp.idPlanningImaging
    LEFT JOIN ref_imaging ri_IGRT ON ri_IGRT.idRefImaging = tp.idIGRTImaging

    LEFT JOIN ref_technique rt ON rt.idRefTechnique = tp.idRefTechnique
    LEFT JOIN ref_modality rm ON rm.idRefModality = tp.idRefModality
    LEFT JOIN ref_planningsystem rps ON rps.idRefPlanningSystem = tp.idRefPlanningSystem
    LEFT JOIN dosedistribution dd ON dd.idDoseDistribution = tp.idDoseDistribution
    LEFT JOIN patientgroup pg ON pg.idPatientGroup = tp.idPatientGroup
    LEFT JOIN ref_exams re ON re.idRefExams = fu.idRefExams
    LEFT JOIN ref_tumor rtu ON rtu.idRefTumor = t.idRefTumor
    LEFT JOIN ref_dosealgorithm rda ON rda.idRefDoseAlgorithm = dd.idRefDoseAlgorithm
    LEFT JOIN studiedmodel smodel ON smodel.idStudiedModel = tp.idStudiedModel
";

// try the precise link first, then fall back to the endpoint (returns one plan either way)
function fetchDetails($pdo, $sqlBase, $whereCol, $id) {
    $stmt = $pdo->prepare($sqlBase . " WHERE $whereCol = :id");
    $stmt->execute(['id' => $id]);
    return $stmt->fetch(PDO::FETCH_ASSOC);
}

$result = null;
if ($idStudiedModel !== null) $result = fetchDetails($pdo, $sql, 'tp.idStudiedModel', $idStudiedModel);
if (!$result && $idEndpoint !== null) $result = fetchDetails($pdo, $sql, 'tp.idEndpoint', $idEndpoint);

if(!$result){
    echo json_encode(["error" => "No data found" ]);
    exit; 
}

$response = [

    "id" => [
        "idDoseDistribution" => $result["idDoseDistribution"], 
        "idEndpoint" => $result["idEndpoint"], 
        "idFollowUp" => $result["idFollowUp"], 
        "idIGRTImaging" => $result["idIGRTImaging"], 
        "idInstitutionInformation" => $result["idInstitutionInformation"], 
        "idPatientGroup" => $result["idPatientGroup"], 
        "idPlanningImaging" => $result["idPlanningImaging"], 
        "idPrescription" => $result["idPrescription"], 
        "idRefModality" => $result["idRefModality"], 
        "idRefPlanningSystem" => $result["idRefPlanningSystem"], 
        "idRefTechnique" => $result["idRefTechnique"], 
        "idTreatmentPlan" => $result["idTreatmentPlan"], 
        "idTumor" => $result["idTumor"], 
    ], 

    "treatmentPlan" => [ 
        "immobilizationSystem" => $result["immobilizationSystem"],
        "beamCollimatorDirection" => $result["beamCollimatorDirection"], 
        "couchDirection" => $result["couchDirection"], 
        "accessories_String" => $result["accessories_String"], 
        "energy" => $result["energy"], 
        "energy_String" => $result["energy_String"], 
        "field_String" => $result["field_String"], 
        "immobilizationSystem" => $result["immobilizationSystem"], 
        "treatmentUnit" => $result["treatmentUnit"], 
        "versionTPS" => $result["versionTPS"]
    ], 

    "followUp" => [
        "duration_Year" => $result["duration_Year"],
        "periodicity" => $result["periodicity"], 
        "objectiveAssessment" => $result["objectiveAssessment"], 
        "subjectiveAssessment" => $result["subjectiveAssessment"],
        "timeModelEndpoint" => $result["timeModelEndpoint"],
        "endpointDescription" => $result["endpointDescription"],
        "comments" => $result["followUp_comments"],
        "nameExams" => $result["nameExams"],
        "nameexams_String" => $result["nameexams_String"],
    ], 

    "tumor" => [
        "typeTumor" => $result["typeTumor"],
        "location" => $result["location"],
        "subLocation" => $result["subLocation"],
        "stageTumorTNM" => $result["stageTumorTNM"],
        "cancerStageAJCC" => $result["cancerStageAJCC"],
        "gtvVolume_cm3" => $result["gtvVolume_cm3"],
        "ctvVolume_cm3" => $result["ctvVolume_cm3"],
        "ptvVolume_cm3" => $result["ptvVolume_cm3"],
        "histologicFinding" => $result["histologicFinding"],

    ],

    "prescription" => [
        "volume" => $result["volume"], 
        "meanTotalDose_Gy" => $result["meanTotalDose_Gy"], 
        "meanTotalDose_String" => $result["meanTotalDose_String"], 
        "totalDoseRange" => $result["totalDoseRange"], 
        "totalDoseStandardDeviation" => $result["totalDoseStandardDeviation"], 
        "fractionPerWeek" => $result["fractionPerWeek"], 
        "numberFractionPerDay" => $result["numberFractionPerDay"], 
        "dosePerFraction" => $result["dosePerFraction"], 
        "overallTreatmentTime" => $result["overallTreatmentTime"], 
        "comments" => $result["prescription_comments"]
    ], 

    "technicalinfo" => [
        "planningSystem" => $result["planningSystem"],
        "manufacture" => $result["manufacture"],
        "language_RPS" => $result["language_RPS"],
        "modality" => $result["modality"],
        "meanEnergy" => $result["meanEnergy"],
        "language_modality" => $result["language_modality"],
        "technique" => $result["technique"],
        "language_technique" => $result["language_technique"],
        "nameTechnique" => $result["nameTechnique"]
    ],

    "dosedistribution" => [
        "idRefDoseAlgorithm" => $result["idRefDoseAlgorithm"],
        "physicalToBiological" => $result["physicalToBiological"],
        "referenceFraction_Gy" => $result["referenceFraction_Gy"],
        "alphaBetaTreatmentConversion_Gy" => $result["alphaBetaTreatmentConversion_Gy"],
        "heterogeneityCorrection" => $result["heterogeneityCorrection"],
        "calculationGrid_mm3" => $result["calculationGrid_mm3"],
        "nameAlgorithm" => $result["nameAlgorithm"],

    ],

    "imaging" => [
        "planning_type" => $result["planning_type"], 
        "planning_Language" => $result["planning_Language"], 
        "IGRT_type" => $result["IGRT_type"], 
        "IGRT_Language" => $result["IGRT_Language"], 
    ],

    "patientGroup" => [
        "numberPopulation" => $result["numberPopulation"],
        "fractionFemale" => $result["fractionFemale"],
        "fractionMasculine" => $result["fractionMale"],
        "ageMean" => $result["ageMean"],
        "ageRange" => [$result["ageRangeMin"] . "-" . $result["ageRangeMax"] ],
        "otherTreatments" => $result["otherTreatments"],
        "chemotherapy" => $result["chemotherapy"],
        "karnofskyScore" => $result["karnofskyScore_percentage"],
        "clinicalHistory" => $result["clinicalHistory"],
        "comments" => $result["patientGroup_comments"],

    ],

    "studiedModel" => [
        "parameter1ConfInterval95min" => $result["parameter1ConfInterval95min"],
        "parameter1ConfInterval95max" => $result["parameter1ConfInterval95max"],
        "parameter1ConfInterval68min" => $result["parameter1ConfInterval68min"],
        "parameter1ConfInterval68max" => $result["parameter1ConfInterval68max"],
        
        "parameter2ConfInterval95min" => $result["parameter2ConfInterval95min"],
        "parameter2ConfInterval95max" => $result["parameter2ConfInterval95max"],
        "parameter2ConfInterval68min" => $result["parameter2ConfInterval68min"],
        "parameter2ConfInterval68max" => $result["parameter2ConfInterval68max"],
        
        "parameter3ConfInterval95min" => $result["parameter3ConfInterval95min"],
        "parameter3ConfInterval95max" => $result["parameter3ConfInterval95max"],
        "parameter3ConfInterval68min" => $result["parameter3ConfInterval68min"],
        "parameter3ConfInterval68max" => $result["parameter3ConfInterval68max"],
        
        "parameter4ConfInterval95min" => $result["parameter4ConfInterval95min"],
        "parameter4ConfInterval95max" => $result["parameter4ConfInterval95max"],
        "parameter4ConfInterval68min" => $result["parameter4ConfInterval68min"],
        "parameter4ConfInterval68max" => $result["parameter4ConfInterval68max"],
        
        "parameter5ConfInterval95min" => $result["parameter5ConfInterval95min"],
        "parameter5ConfInterval95max" => $result["parameter5ConfInterval95max"],
        "parameter5ConfInterval68min" => $result["parameter5ConfInterval68min"],
        "parameter5ConfInterval68max" => $result["parameter5ConfInterval68max"],
        "auc" => $result["auc"],
        "aic" => $result["aic"],
    ],
    

    

    ]; 

echo json_encode($response);

?>  