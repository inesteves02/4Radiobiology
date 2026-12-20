<?php

require_once 'db.php';
header('Content-Type: application/json'); //inform the client that fitler_results will sent json information 

$data = json_decode(file_get_contents('php://input'), true); 


$organType = isset($data['organType']) ? trim($data['organType']) : ''; //determine if organType exists in the data if not return ''
$modelTypes = isset($data['modelType']) && is_array($data['modelType']) ? $data['modelType'] : []; //check if modelType exists and is an array
$organNames = isset($data['organName']) && is_array($data['organName']) ? $data['organName'] : [];
$tumorTypes = isset($data['tumorType']) && is_array($data['tumorType']) ? $data['tumorType'] : [];
$severities = isset($data['severity']) && is_array($data['severity']) ? $data['severity'] : [];
$endpointNames = isset($data['endpointName']) && is_array($data['endpointName']) ? $data['endpointName'] : [];
$modalities = isset($data['modality']) && is_array($data['modality']) ? $data['modality'] : [];
$authorNames = isset($data['authorName']) && is_array($data['authorName']) ? $data['authorName'] : [];

$whereClauses = []; 
$params = [];


if (!empty($organType)) {
    $whereClauses[] = "s.type = :organType";
    $params[':organType'] = $organType; //put the organType in the array param 
}

if (!empty($modelTypes)) {
    $inClause = [];
    foreach ($modelTypes as $index => $model) {
        $key = ":modelType_$index";
        $inClause[] = $key;
        $params[$key] = $model; //put the $model index i in the i place 
    }
    $whereClauses[] = "rm.nameModel IN (" . implode(',', $inClause) . ")"; //concatenate the name of the models selected 
}

if (!empty($organNames)) {
    $inClause = [];
    foreach ($organNames as $index => $organ) {
        $key = ":organName_$index";
        $inClause[] = $key;
        $params[$key] = $organ;
    }
    $whereClauses[] = "rs.nameStructure IN (" . implode(',', $inClause) . ")";
}

if (!empty($tumorTypes)) {
    $inClause = [];
    foreach ($tumorTypes as $index => $tumor) {
        $key = ":tumorType_$index";
        $inClause[] = $key;
        $params[$key] = $tumor;
    }
    // tumor type is reached through treatmentplan -> tumor -> ref_tumor for the same endpoint;
    // use a subquery so joining does not multiply the studiedmodel rows
    $whereClauses[] = "sm.idEndpoint IN (
        SELECT tp.idEndpoint
        FROM treatmentplan tp
        JOIN tumor t ON t.idTumor = tp.idTumor
        JOIN ref_tumor rtu ON rtu.idRefTumor = t.idRefTumor
        WHERE rtu.typeTumor IN (" . implode(',', $inClause) . ")
    )";
}

if (!empty($severities)) {
    $inClause = [];
    foreach ($severities as $index => $severity) {
        $key = ":severity_$index";
        $inClause[] = $key;
        $params[$key] = $severity;
    }
    // severity (grade) lives on the endpoint linked to the studied model
    $whereClauses[] = "e.severity IN (" . implode(',', $inClause) . ")";
}

if (!empty($endpointNames)) {
    $inClause = [];
    foreach ($endpointNames as $index => $endpoint) {
        $key = ":endpointName_$index";
        $inClause[] = $key;
        $params[$key] = $endpoint;
    }
    // endpoint name lives on the endpoint linked to the studied model
    $whereClauses[] = "e.nameEndpoint IN (" . implode(',', $inClause) . ")";
}

if (!empty($modalities)) {
    // a stored modality can combine several values ("Photons Electrons"), so each
    // selected option matches with a contains (LIKE) instead of an exact IN
    $likeClauses = [];
    foreach ($modalities as $index => $modality) {
        $key = ":modality_$index";
        $likeClauses[] = "rmo.modality LIKE $key";
        $params[$key] = '%' . $modality . '%';
    }
    // modality is reached through treatmentplan -> ref_modality for the same endpoint;
    // use a subquery so joining does not multiply the studiedmodel rows
    $whereClauses[] = "sm.idEndpoint IN (
        SELECT tp.idEndpoint
        FROM treatmentplan tp
        JOIN ref_modality rmo ON rmo.idRefModality = tp.idRefModality
        WHERE " . implode(' OR ', $likeClauses) . "
    )";
}

if (!empty($authorNames)) {
    $inClause = [];
    foreach ($authorNames as $index => $author) {
        $key = ":authorName_$index";
        $inClause[] = $key;
        $params[$key] = $author;
    }
    // author name lives on the publication reference linked to the studied model
    $whereClauses[] = "refp.nameAuthor IN (" . implode(',', $inClause) . ")";
}

$whereSQL = '';
if (!empty($whereClauses)) {
    $whereSQL = "WHERE " . implode(" AND ", $whereClauses); // put all the $whereClause variable with the Where 
}

$sql = "
  SELECT 
      sm.*, 
      rm.nameModel AS refModelName, 
      s.idStructure AS idStructure, 
      e.nameEndpoint AS endpointName, 
      e.severity AS endpointScore, 
      crd.idResponseData AS idResponseDataLabel,
      sm.parameter1Value, rm.parameter1Name, rm.parameter1Unit,
      sm.parameter2Value, rm.parameter2Name, rm.parameter2Unit,
      sm.parameter3Value, rm.parameter3Name, rm.parameter3Unit,
      sm.parameter4Value, rm.parameter4Name, rm.parameter4Unit,
      sm.parameter5Value, rm.parameter5Name, rm.parameter5Unit,
      refp.nameAuthor, refp.title , refp.publication , refp.year , refp.othersInfo, refp.doi, refp.url,
      s.sliceThickness1_Mm, s.sliceThickness2_Mm, s.outlineDescription,
      rs.nameStructure
  FROM studiedmodel sm
  LEFT JOIN ref_model rm ON sm.idRefModel = rm.idRefModel
  LEFT JOIN structure s ON sm.idStructure = s.idStructure 
  LEFT JOIN ref_endpoint e ON sm.idEndpoint = e.idEndpoint
  LEFT JOIN clinicalresponsedata crd ON sm.idResponseData = crd.idResponseData
  LEFT JOIN ref_structure rs ON rs.idRefStructure = s.idRefStructure
  LEFT JOIN reference_pub refp ON refp.idReference = sm.idReference

  $whereSQL 
";


try {
    $stmt = $pdo->prepare($sql);
    foreach ($params as $key => $val) { //for each entry in the $param array, bind the value to its placeholder --> safe from SQL injection 
        $stmt->bindValue($key, $val); 
    }
    $stmt->execute();
    $results = $stmt->fetchAll(PDO::FETCH_ASSOC);
    echo json_encode($results);
} catch (PDOException $e) {
    echo json_encode(["error" => $e->getMessage()]);
}


?> 