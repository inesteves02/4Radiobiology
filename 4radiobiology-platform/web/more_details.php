<?php
require_once __DIR__ . '/includes/nav_active.php'; // navActive() for the navbar
require_once 'includes/db.php';

// The "More Details" link in the Model Comparison table points here with
// id = idStudiedModel (see filter_results.js). From that single id we walk every
// related table and present the SAME curated fields the Model Comparison tabs show
// (same labels and transforms), only laid out as vertical key/value cards per theme.

$id = (isset($_GET['id']) && is_numeric($_GET['id'])) ? intval($_GET['id']) : null;

/** Fetch a single row from $table by primary-key column $pkCol. Table/column names are hardcoded (safe). */
function fetchOne(PDO $pdo, string $table, string $pkCol, $idValue) {
    if ($idValue === null || $idValue === '') return null;
    $stmt = $pdo->prepare("SELECT * FROM `$table` WHERE `$pkCol` = :id");
    $stmt->execute(['id' => $idValue]);
    $row = $stmt->fetch(PDO::FETCH_ASSOC);
    return $row ?: null;
}

/** Fetch every row from $table where $col = value. */
function fetchAllBy(PDO $pdo, string $table, string $col, $value): array {
    if ($value === null || $value === '') return [];
    $stmt = $pdo->prepare("SELECT * FROM `$table` WHERE `$col` = :v");
    $stmt->execute(['v' => $value]);
    return $stmt->fetchAll(PDO::FETCH_ASSOC);
}

$studiedModel = null;
$refModel = $refStructure = $endpoint = $reference = $structure = null;
$modelQualityRows = [];  // model-level "Model Quality" table
$referencesRows   = [];  // model-level "References" table
$planCards        = [];  // one entry per treatment plan, each holding its per-plan tables

// -------- helpers that mirror the Model Comparison tabs (filter_results.js) ----------

/** Normalise a cell value: null for empty / literal "null". */
function fmtVal($v): ?string {
    if ($v === null) return null;
    $s = trim((string)$v);
    if ($s === '' || strtolower($s) === 'null') return null;
    return $s;
}

/** 1 -> "Yes", 0 -> "No", empty -> null (same as the comparison tables). */
function yesNo($v): ?string {
    if ($v === null || $v === '') return null;
    return ((int)$v === 1) ? 'Yes' : 'No';
}

/** Compact grade label from a raw severity string (port of formatGrade). */
function formatGrade($raw): string {
    if ($raw === null) return '';
    $s = trim((string)$raw);
    if ($s === '' || strtolower($s) === 'null') return '';

    if (preg_match('/(?:≥|>=)\s*([1-5])(?!\d)/u', $s, $m)) return 'G≥' . $m[1];

    $grades = [];
    foreach (preg_split('/[\s,]+/u', $s) as $p) {
        if (preg_match('/^[1-5]$/', $p)) $grades[(int)$p] = (int)$p;
    }
    $grades = array_values($grades);
    sort($grades);

    if (count($grades) === 0) return $s;
    if (count($grades) === 1) return 'G' . $grades[0];

    $min = $grades[0];
    $max = $grades[count($grades) - 1];
    $contiguous = true;
    foreach ($grades as $i => $g) { if ($g !== $min + $i) { $contiguous = false; break; } }
    if ($contiguous) return $min === 1 ? 'G≤' . $max : 'G' . $min . '–' . $max;

    return implode(', ', array_map(fn($g) => 'G' . $g, $grades));
}

if ($id !== null) {
    $studiedModel = fetchOne($pdo, 'studiedmodel', 'idStudiedModel', $id);

    if ($studiedModel) {
        $refModel     = fetchOne($pdo, 'ref_model', 'idRefModel', $studiedModel['idRefModel']);
        $structure    = fetchOne($pdo, 'structure', 'idStructure', $studiedModel['idStructure']);
        $refStructure = $structure ? fetchOne($pdo, 'ref_structure', 'idRefStructure', $structure['idRefStructure']) : null;
        $endpoint     = fetchOne($pdo, 'ref_endpoint', 'idEndpoint', $studiedModel['idEndpoint']);
        $reference    = fetchOne($pdo, 'reference_pub', 'idReference', $studiedModel['idReference']);

        // ---- Model-level tables (each rendered as its own captioned table) ----
        // Model Quality tab
        $modelQualityRows = [
            'Method' => $studiedModel['method'] ?? null,
            'Quid²'  => $studiedModel['quid'] ?? null,
            'AUC'    => $studiedModel['auc'] ?? null,
            'AIC'    => $studiedModel['aic'] ?? null,
        ];
        // References tab
        $referencesRows = [
            'Model reference' => [
                'text' => $refModel['nameReference'] ?? null,
                'url'  => $refModel['linkReference'] ?? null,
            ],
            'Author'      => $reference['nameAuthor'] ?? null,
            'Title'       => $reference['title'] ?? null,
            'Publication' => $reference['publication'] ?? null,
            'Year'        => $reference['year'] ?? null,
            'DOI'         => ['text' => $reference['doi'] ?? null, 'url' => $reference['url'] ?? null],
        ];

        // slice thickness matches the Imaging tab (stored value shown ×10)
        $st = $structure['sliceThickness1_Mm'] ?? null;
        $sliceThickness = ($st !== null && $st !== '' && (float)$st != 0.0) ? (float)$st * 10 : null;

        // grade is model-level (endpoint severity), shown per plan like the comparison tab
        $grade = formatGrade($endpoint['severity'] ?? null);

        // A studied model can have one or more treatment plans linked directly by
        // idStudiedModel. Fall back to the endpoint link if the direct link is empty.
        $treatmentPlans = fetchAllBy($pdo, 'treatmentplan', 'idStudiedModel', $id);
        if (!$treatmentPlans && $studiedModel['idEndpoint']) {
            $treatmentPlans = fetchAllBy($pdo, 'treatmentplan', 'idEndpoint', $studiedModel['idEndpoint']);
        }

        foreach ($treatmentPlans as $tp) {
            $followUp     = fetchOne($pdo, 'followup', 'idFollowUp', $tp['idFollowUp']);
            $prescription = fetchOne($pdo, 'prescription', 'idPrescription', $tp['idPrescription']);
            $tumor        = fetchOne($pdo, 'tumor', 'idTumor', $tp['idTumor']);
            $refTumor     = $tumor ? fetchOne($pdo, 'ref_tumor', 'idRefTumor', $tumor['idRefTumor']) : null;
            $patientGroup = fetchOne($pdo, 'patientgroup', 'idPatientGroup', $tp['idPatientGroup']);
            $doseDist     = fetchOne($pdo, 'dosedistribution', 'idDoseDistribution', $tp['idDoseDistribution']);
            $refDoseAlgo  = $doseDist ? fetchOne($pdo, 'ref_dosealgorithm', 'idRefDoseAlgorithm', $doseDist['idRefDoseAlgorithm']) : null;
            $refTechnique = fetchOne($pdo, 'ref_technique', 'idRefTechnique', $tp['idRefTechnique']);
            $refModality  = fetchOne($pdo, 'ref_modality', 'idRefModality', $tp['idRefModality']);
            $refPlanning  = fetchOne($pdo, 'ref_planningsystem', 'idRefPlanningSystem', $tp['idRefPlanningSystem']);
            $planImaging  = fetchOne($pdo, 'ref_imaging', 'idRefImaging', $tp['idPlanningImaging']);
            $igrtImaging  = fetchOne($pdo, 'ref_imaging', 'idRefImaging', $tp['idIGRTImaging']);

            // Energy: plan energy, else its string, else the modality's mean energy
            if (isset($tp['energy']) && $tp['energy'] !== null && $tp['energy'] !== '') {
                $energy = $tp['energy'];
            } elseif (!empty($tp['energy_String'])) {
                $energy = $tp['energy_String'];
            } else {
                $energy = $refModality['meanEnergy'] ?? null;
            }

            // Mean dose: numeric value, else the free-text string
            $meanDose = (($prescription['meanTotalDose_Gy'] ?? null) !== null && $prescription['meanTotalDose_Gy'] !== '')
                ? $prescription['meanTotalDose_Gy']
                : ($prescription['meanTotalDose_String'] ?? null);

            // % Male: fraction of the population that is male
            $pctMale = null;
            if ($patientGroup) {
                $fm = $patientGroup['fractionMale'] ?? null;
                $np = $patientGroup['numberPopulation'] ?? null;
                if ($fm !== null && $fm !== '' && $np) $pctMale = number_format(($fm / $np) * 100, 2);
            }

            // Age range: "min-max"
            $ageRange = null;
            if ($patientGroup) {
                $amn = fmtVal($patientGroup['ageRangeMin'] ?? null);
                $amx = fmtVal($patientGroup['ageRangeMax'] ?? null);
                if ($amn !== null || $amx !== null) $ageRange = ($amn ?? '') . '-' . ($amx ?? '');
            }

            // One entry per per-plan Model Comparison table (heading => rows).
            // Kept in the same tab order design3.php uses.
            $planCards[] = [
                'id'     => $tp['idTreatmentPlan'],
                'groups' => [
                    'Endpoint Assessment' => [
                        'Endpoint Description'  => $followUp['endpointDescription'] ?? null,
                        'Grade'                 => $grade,
                        'Time'                  => $followUp['timeModelEndpoint'] ?? null,
                        'Objective Assessment'  => $followUp['objectiveAssessment'] ?? null,
                        'Subjective Assessment' => $followUp['subjectiveAssessment'] ?? null,
                        'Comments'              => $followUp['comments'] ?? null,
                    ],
                    'Patient Group' => [
                        'Nb Patients'         => $patientGroup['numberPopulation'] ?? null,
                        '% Male'              => $pctMale,
                        'Age Mean'            => $patientGroup['ageMean'] ?? null,
                        'Age Range'           => $ageRange,
                        'Other Treatments'    => $patientGroup['otherTreatments'] ?? null,
                        'Chemotherapy'        => $patientGroup['chemotherapy'] ?? null,
                        'Karnofsky Score (%)' => $patientGroup['karnofskyScore_percentage'] ?? null,
                        'Clinical History'    => $patientGroup['clinicalHistory'] ?? null,
                    ],
                    'Tumor' => [
                        'Tumor Type' => $refTumor['typeTumor'] ?? null,
                        'Location'   => $tumor['location'] ?? null,
                        'Stage TNM'  => $tumor['stageTumorTNM'] ?? null,
                        'Stage AJCC' => $tumor['cancerStageAJCC'] ?? null,
                        'Histology'  => $tumor['histologicFinding'] ?? null,
                    ],
                    'Imaging' => [
                        'Immobilization System' => $tp['immobilizationSystem'] ?? null,
                        'Planning Image'        => $planImaging['type'] ?? null,
                        'Slice Thickness (mm)'  => $sliceThickness,
                        'IGRT'                  => $igrtImaging['type'] ?? null,
                    ],
                    'Prescription' => [
                        'Target Volume'  => $prescription['volume'] ?? null,
                        'Mean Dose (Gy)' => $meanDose,
                        'Dose Range (Gy)'=> $prescription['totalDoseRange'] ?? null,
                        'Fr/wk'          => $prescription['fractionPerWeek'] ?? null,
                        'Fr/Day'         => $prescription['numberFractionPerDay'] ?? null,
                        'Dose/Fr (Gy)'   => $prescription['dosePerFraction'] ?? null,
                        'OTT (Days)'     => $prescription['overallTreatmentTime'] ?? null,
                    ],
                    'Treatment' => [
                        'Technique'       => $refTechnique['technique'] ?? null,
                        'Treatment Unit'  => $tp['treatmentUnit'] ?? null,
                        'Modality'        => $refModality['modality'] ?? null,
                        'Energy (MV/MeV)' => $energy,
                        'Fields'          => $tp['field_String'] ?? null,
                    ],
                    'TPS' => [
                        'Planning System' => $refPlanning['planningSystem'] ?? null,
                        'TPS Version'     => $tp['versionTPS'] ?? null,
                        'Manufacture'     => $refPlanning['manufacture'] ?? null,
                    ],
                    'Dose Distribution' => [
                        'Dose Algorithm'                 => $refDoseAlgo['nameAlgorithm'] ?? null,
                        'Heterogeneity Correction'       => yesNo($doseDist['heterogeneityCorrection'] ?? null),
                        'Calculation Grid (mm³)'         => $doseDist['calculationGrid_mm3'] ?? null,
                        'Fractionation Correction'       => yesNo($doseDist['physicalToBiological'] ?? null),
                        'Reference Fr (Gy)'              => $doseDist['referenceFraction_Gy'] ?? null,
                        'ɑ/β Treatment Conversion (Gy)'  => $doseDist['alphaBetaTreatmentConversion_Gy'] ?? null,
                    ],
                ],
            ];
        }
    }
}

/** Keep only rows with a value. Each value is a scalar or ['text'=>, 'url'=>]. */
function normRows(array $rows): array {
    $out = [];
    foreach ($rows as $label => $val) {
        $url = null;
        $text = $val;
        if (is_array($val)) { $text = $val['text'] ?? null; $url = $val['url'] ?? null; }
        $text = fmtVal($text);
        if ($text === null) continue;
        $out[$label] = ['text' => $text, 'url' => $url];
    }
    return $out;
}

/** Render one Model Comparison table. The table name is the blue caption/header line
 *  of the table itself (same look as the other tables). Skipped when it has no data. */
function renderTableGroup(string $heading, array $rows): void {
    $rows = normRows($rows);
    if (!$rows) return;

    echo "<table class='record'>";
    echo "<caption>" . htmlspecialchars($heading) . "</caption><tbody>";
    foreach ($rows as $label => $cell) {
        echo "<tr><th>" . htmlspecialchars($label) . "</th><td>";
        if ($cell['url']) {
            echo "<a href='" . htmlspecialchars($cell['url']) . "' target='_blank' rel='noopener'>"
                . htmlspecialchars($cell['text']) . "</a>";
        } else {
            echo htmlspecialchars($cell['text']);
        }
        echo "</td></tr>";
    }
    echo "</tbody></table>";
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <title>Model Details</title>
    <link rel="stylesheet" href="assets/css/style_design3.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style_design3.css'); ?>">
    <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
    <style>
      .details-title { color: #2980b9; font-family: Arial, sans-serif; margin: 0 0 16px; }

      /* clean Model / Structure / Endpoint summary bar */
      .model-summary {
        display: flex;
        flex-wrap: wrap;
        gap: 40px;
        background: #f5f8fa;
        border-left: 3px solid #2980b9;
        padding: 14px 20px;
        margin-bottom: 28px;
        border-radius: 6px;
      }
      .model-summary .label {
        display: block;
        color: #777;
        text-transform: uppercase;
        font-size: 12px;
        letter-spacing: 0.5px;
        margin-bottom: 2px;
      }
      .model-summary .value { color: #2c3e50; font-weight: 600; font-size: 17px; }
      .model-summary .summary-title { flex: 1 1 100%; }
      .model-summary .summary-title .value { font-size: 15px; font-weight: 500; }
      .model-summary .summary-title a { color: #2980b9; text-decoration: none; }
      .model-summary .summary-title a:hover { text-decoration: underline; }

      /* masonry-style columns: tables flow down each column and pack tightly, so the
         empty space under a short table is filled by the next one instead of a gap */
      .details-grid {
        column-width: 360px;
        column-gap: 20px;
        margin-top: 24px;
      }
      .details-grid table.record {
        break-inside: avoid;      /* never split a table across two columns */
        -webkit-column-break-inside: avoid;
        margin-bottom: 20px;
      }
      /* the treatment-plan divider always spans every column on its own line */
      .details-grid .plan-divider { column-span: all; }

      /* record cards reuse the Model Comparison table look */
      table.record {
        width: 100%;
        border-collapse: collapse;
        font-family: Arial, sans-serif;
        font-size: 14px;
        background-color: white;
        box-shadow: 0 0 10px rgba(0,0,0,0.1);
      }
      table.record caption {
        background-color: #2980b9;
        color: white;
        text-transform: uppercase;
        text-align: left;
        font-weight: bold;
        padding: 12px;
      }
      table.record th, table.record td {
        border: 1px solid #ddd;
        padding: 10px 12px;
        text-align: left;
        word-break: break-word;
      }
      table.record th { width: 45%; color: #333; background-color: #f2f6f9; font-weight: 600; }
      table.record tbody tr:nth-child(even) td { background-color: #f9f9f9; }
      table.record .null { color: #bbb; }
      table.record .record-empty td { color: #999; font-style: italic; text-align: center; background: #fff; }

      .plan-divider {
        color: #fff;
        background: #212b32;
        font-family: Arial, sans-serif;
        padding: 10px 16px;
        border-radius: 6px;
        margin-top: 44px;
      }
      .not-found { padding: 40px; text-align: center; color: #c0392b; font-size: 18px; }
    </style>
</head>
<body>
<header>
  <div class="navbar">
    <a href="index.php"><img src="assets/images/4RBlogov3.png" alt="IBEB Logo" class="section-logo-navbar" /></a>
    <a href="index.php"<?php echo navActive('index.php'); ?>> Home </a>
    <a href="models_available.php"<?php echo navActive('models_available.php', 'model_description.php', 'more_details.php'); ?>> Endpoints Models Description</a>
    <a href="design3.php"<?php echo navActive('design3.php'); ?>>Model Comparison</a>
    <a href="glossary.php"<?php echo navActive('glossary.php'); ?>> Glossary </a>
    <a href="useful_links.php"<?php echo navActive('useful_links.php'); ?>> Useful Links </a>
    <a href="index.php" class="site-title">4Radiobiology Library</a>
  </div>
</header>

<main class="page-main">
<?php if ($id === null): ?>
    <p class="not-found">No valid model id was provided.</p>
<?php elseif (!$studiedModel): ?>
    <p class="not-found">No studied model found for id <?= htmlspecialchars((string)$id) ?>.</p>
<?php else: ?>
    <?php
        $modelName    = $refModel['nameModel']         ?? '—';
        $organName    = $refStructure['nameStructure'] ?? '—';
        $endpointName = $endpoint['nameEndpoint']       ?? '—';
        $authorName   = $reference['nameAuthor'] ?? null;
        $refYear      = $reference['year'] ?? null;
        $refTitle     = $reference['title'] ?? null;
        $refUrl       = $reference['url'] ?? null;
        $authorLine   = trim(($authorName ?? '—') . ($refYear ? " ($refYear)" : ''));
    ?>
    <h1 class="details-title">Model Details</h1>

    <div class="model-summary">
        <div><span class="label">Structure</span><span class="value"><?= htmlspecialchars($organName) ?></span></div>
        <div><span class="label">Model</span><span class="value"><?= htmlspecialchars($modelName) ?></span></div>
        <div><span class="label">Endpoint</span><span class="value"><?= htmlspecialchars($endpointName) ?></span></div>
        <div><span class="label">Author</span><span class="value"><?= htmlspecialchars($authorLine) ?></span></div>
        <?php if ($refTitle): ?>
        <div class="summary-title">
            <span class="label">Article</span>
            <span class="value">
                <?php if ($refUrl): ?>
                    <a href="<?= htmlspecialchars($refUrl) ?>" target="_blank"><?= htmlspecialchars($refTitle) ?></a>
                <?php else: ?>
                    <?= htmlspecialchars($refTitle) ?>
                <?php endif; ?>
            </span>
        </div>
        <?php endif; ?>
    </div>

    <?php
    // One table per Model Comparison table, in the same order as the tabs in
    // design3.php: Endpoint Assessment, Model Quality, Patient Group, Tumor, Imaging,
    // Prescription, Treatment, TPS, Dose Distribution, References.
    // The two model-level tables (Model Quality, References) are shown once; the eight
    // per-plan tables repeat under a divider when a model has more than one plan.
    // Everything sits in masonry columns so tables pack next to one another.
    echo '<div class="details-grid">';
    if (empty($planCards)) {
        renderTableGroup('Model Quality', $modelQualityRows);
        renderTableGroup('References', $referencesRows);
    } else {
        foreach ($planCards as $i => $plan) {
            if (count($planCards) > 1) {
                echo '<h2 class="plan-divider">Treatment Plan #' . ($i + 1) . '</h2>';
            }
            $g = $plan['groups'];
            renderTableGroup('Endpoint Assessment', $g['Endpoint Assessment']);
            if ($i === 0) renderTableGroup('Model Quality', $modelQualityRows);
            renderTableGroup('Patient Group',     $g['Patient Group']);
            renderTableGroup('Tumor',             $g['Tumor']);
            renderTableGroup('Imaging',           $g['Imaging']);
            renderTableGroup('Prescription',      $g['Prescription']);
            renderTableGroup('Treatment',         $g['Treatment']);
            renderTableGroup('TPS',               $g['TPS']);
            renderTableGroup('Dose Distribution', $g['Dose Distribution']);
            if ($i === 0) renderTableGroup('References', $referencesRows);
        }
    }
    echo '</div>';
    ?>
<?php endif; ?>
</main>

<footer class="site-footer">
    <div class="footer-content">
        <div class="footer-email">
            <a href="mailto:4radiobiology@fc.ul.pt">Email us</a>
        </div>
        <div class="footer-logos">
            <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank" rel="noopener"><img src="assets/images/ibeb_footer.jpeg" alt="IBEB"></a>
            <a href="https://ciencias.ulisboa.pt/" target="_blank" rel="noopener"><img src="assets/images/ciencias_college_footer.png" alt="FCUL"></a>
            <a href="https://www.lasige.pt/" target="_blank" rel="noopener"><img src="assets/images/lasige_footer.png" alt="LASIGE"></a>
        </div>
        <div class="footer-copyright">
            <span>&copy; 4Radiobiology 2026</span>
        </div>
    </div>
</footer>

<script src="assets/js/scroll_buttons.js?v=3" defer></script>
</body>
</html>
