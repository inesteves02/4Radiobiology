<?php
/*
 * ============================================================================
 *  MODEL DESCRIPTIONS 
 * ============================================================================
 *
 *  MATHEMATICAL FORMULAS
 *  ---------------------
 *  Inside a 'long' text, write formulas in LaTeX between \[ and \] :
 *
 *      <div class="formula">\[ t = \frac{D - TD_{50}(V)}{m \cdot TD_{50}(V)} \]</div>
 *
 *  MathJax renders them as real equations on model_description.php.
 *  Use \( ... \) instead of \[ ... \] for a formula inside a sentence.
 *  Cheat sheet : fractions \frac{a}{b} | powers a^{b} | indices a_{b}
 *                square root \sqrt{x} | integral \int_{-\infty}^{t}
 *                greek \pi \gamma \alpha | multiplication \cdot
 *
 *  REFERENCES
 *  ----------
 *  Model-level references are kept in the description entries below.
 * ============================================================================
 */

$MODEL_DESCRIPTIONS = [

    // ------------------------------------------------------------------ LKB
    'lkb' => [
        'short' => 'The Lyman–Kutcher–Burman (LKB) model is one of the most widely used mathematical models for estimating Normal Tissue Complication Probability (NTCP) in Radiation Therapy (RT) combining two complementary contributions: the probabilistic framework originally proposed by Lyman and the effective volume method developed by Kutcher and Burman.',
        'long'  => <<<'HTML'
<p>
Lyman's original model represented a major advance in predicting normal tissue complications. However, it was intended for situations in which a uniform dose was delivered to a specified fraction of an organ, while in clinical practice modern RT techniques produce highly heterogeneous dose distributions.
</p>

<h2>The effective volume</h2>

<p>
To overcome this limitation, Kutcher and Burman introduced the concept of the effective volume, allowing Lyman's model to be applied to non-uniform dose distributions, using the equation:
</p>

<div class="formula">\[ V_{eff} = \sum_{i} v_{i} \left( \frac{D_{i}}{D_{max}} \right)^{1/n} \]</div>

<ul>
    <li><strong>v<sub>i</sub></strong> represents the fraction of the organ volume receiving a dose D<sub>i</sub>.</li>
    <li><strong>D<sub>i</sub></strong> is the dose corresponding to each Dose-Volume Histogram (DVH) bin.</li>
    <li><strong>D<sub>max</sub></strong> is the maximum dose delivered to the organ.</li>
    <li><strong>n</strong> is the volume-effect parameter introduced by Lyman. It describes how strongly the irradiated volume influences tissue toxicity. Values of <em>n</em> close to 0 indicate that the organ behaves like a serial structure, where damage to a small volume may be sufficient to produce a complication. Values close to 1 indicate behaviour typical of parallel organs, where toxicity depends mainly on the fraction of the organ irradiated.</li>
</ul>

<p>
An equivalent dose, D<sub>eff</sub>, can then be derived, using the expression:
</p>

<div class="formula">\[ D_{eff} = \left( \sum_{i} v_{i} \, D_{i}^{\,1/n} \right)^{n} \]</div>

<h2>Comparing the equivalent dose with the tolerance dose</h2>

<p>
And to quantify the difference between the delivered dose and the tissue tolerance dose, <em>t</em> is calculated as:
</p>

<div class="formula">\[ t = \frac{D_{eff} - TD_{50}}{m \cdot TD_{50}} \]</div>

<ul>
    <li><strong>TD<sub>50</sub></strong> is the tolerance dose associated with a 50% probability of complication when the entire organ is uniformly irradiated.</li>
    <li><strong>m</strong> determines the slope of the dose&ndash;response curve around TD<sub>50</sub>. A small value of <em>m</em> produces a steep curve, meaning that a small increase in dose results in a rapid increase in complication probability. A larger <em>m</em> produces a more gradual transition.</li>
</ul>

<h2>From t to a complication probability</h2>

<p>
The probability of developing a radiation-induced complication is then determined using the cumulative normal distribution:
</p>

<div class="formula">\[ NTCP = \frac{1}{\sqrt{2\pi}} \int_{-\infty}^{\,t} e^{-x^{2}/2} \, dx \]</div>

<p>
The main advantage of this approach is that it converts a heterogeneous dose distribution into a single equivalent volume capable of producing the same biological effect. As a result, the model became applicable to 3D RT treatment planning, allowing NTCP estimation even when dose distributions are highly heterogeneous.
</p>
HTML,
        'references' => [
            '<a href="https://www.sciencedirect.com/science/article/abs/pii/0360301691901732?via%3Dihub" target="_blank" rel="noopener noreferrer">Kutcher et al., 1991</a>',
            '<a href="https://pubmed.ncbi.nlm.nih.gov/2722599/" target="_blank" rel="noopener noreferrer">Kutcher and Burman 1989</a>',
            '<a href="https://pubmed.ncbi.nlm.nih.gov/3867079/" target="_blank" rel="noopener noreferrer">Lyman, 1985</a>',
        ],
    ],

    // ---------------------------------------------------------------- gLKB
    'glkb' => [
        'short' => 'Generalized formulation of the Lyman-Kutcher-Burman model: the Dose Volume Histogram is first reduced to an Equivalent Uniform Dose (EUD), which is then converted into a complication probability by a cumulative normal (probit) distribution.',
        'long'  => <<<'HTML'
<p>
The generalized Lyman-Kutcher-Burman (LKB) model considers that radiation toxicity depends on the dose but also on the volume of tissue irradiated by introducing a parameter that describes the importance of the irradiated volume in determining the probability of tissue injury.
</p>

<h2>The Equivalent Uniform Dose (EUD)</h2>

<p>
The mathematical model initially proposed by Lyman requires a single representative dose value. Thus, the Dose Volume Histogram (DVH) is converted into an Equivalent Uniform Dose (EUD). EUD represents a hypothetical uniform Dose that would produce the same biological effect as the actual non-uniform dose distribution and can be calculated using the expression:
</p>

<div class="formula">\[ EUD = \left( \sum_{i} v_{i} \, D_{i}^{\,1/n} \right)^{n} \qquad \text{or} \qquad EUD = \left( \sum_{i} v_{i} \, D_{i}^{\,a} \right)^{1/a} \]</div>

<ul>
    <li><strong>D<sub>i</sub></strong> is the dose received by subvolume <em>i</em>;</li>
    <li><strong>v<sub>i</sub></strong> is the corresponding fractional volume;</li>
    <li><strong>a</strong> is an organ-specific parameter describing the volume effect, related to <em>n</em> by <em>n</em> = 1/<em>a</em>.</li>
</ul>

<p>
Both formulations produce the same Equivalent Uniform Dose and differ only in the notation adopted by different authors. The parameter <em>a</em> (or equivalently <em>n</em>) determines the influence of irradiated volume on the biological response. For organs with serial behaviour, high-dose regions contribute more strongly to the EUD, whereas in parallel organs the calculation gives greater importance to the irradiated volume.
</p>

<p>
By reducing a complex dose distribution to one biologically equivalent dose, the model becomes easier to apply while still accounting for the effects of dose heterogeneity typically found in today's RT plans.
</p>

<h2>From the EUD to a complication probability</h2>

<p>
In the generalized LKB model, the Probability of Normal Tissue Complication (NTCP) is estimated using a cumulative normal (probit) distribution, using the expression:
</p>

<div class="formula">\[ NTCP = \frac{1}{\sqrt{2\pi}} \int_{-\infty}^{\,t} e^{-x^{2}/2} \, dx \]</div>

<p>
Where <em>t</em>, quantifies the difference between the delivered dose and the tissue tolerance dose, and is calculated by:
</p>

<div class="formula">\[ t = \frac{EUD - TD_{50}}{m \cdot TD_{50}} \]</div>

<h2>The three tissue-specific parameters</h2>

<p>
Together, three tissue-specific parameters determine the relationship between radiation dose and the probability of normal tissue complications and define the shape of the NTCP curve:
</p>

<ul>
    <li><strong>TD<sub>50</sub></strong> is the tolerance dose associated with a 50% probability of complication when the entire organ is uniformly irradiated. It reflects the intrinsic radiosensitivity of the tissue.</li>
    <li><strong>m</strong> determines the steepness of the dose&ndash;response curve around TD<sub>50</sub>. A small value of <em>m</em> produces a steep curve, meaning that a small increase in dose results in a rapid increase in complication probability. A larger <em>m</em> produces a more gradual transition.</li>
    <li><strong>n</strong> is the volume-effect parameter. It describes how strongly the irradiated volume influences tissue toxicity. Values of <em>n</em> close to 0 indicate that the organ behaves like a serial structure, where damage to a small volume may be sufficient to produce a complication. Values close to 1 indicate behaviour typical of parallel organs, where toxicity depends mainly on the fraction of the organ irradiated.</li>
</ul>

<p>
The LKB model remains the most widely used NTCP model in RT because it combines radiobiological principles with patient dosimetry information to estimate the probability of normal tissue complications. Although newer approaches incorporating imaging biomarkers, machine learning and patient-specific biological information are emerging, the LKB model continues to be one of the fundamental tools in radiobiological modelling and RT treatment planning.
</p>
HTML,
        'references' => [
            '<a href="https://doi.org/10.1088/0031-9155/53/1/002" target="_blank" rel="noopener noreferrer">Luxton et al., 2008</a>',
            '<a href="https://doi.org/10.1118/1.598063" target="_blank" rel="noopener noreferrer">Niemierko, 1999</a>',
            '<a href="https://doi.org/10.1118/1.598063" target="_blank" rel="noopener noreferrer">Niemierko, 1997</a>',
        ],
    ],

    // --------------------------------------------------------------- Lyman
    'lyman' => [
        'short' => 'Lyman\'s model was originally proposed by Lyman in 1985 and later extended by Kutcher and Burman to account for non-uniform dose distributions, making it applicable to modern Radiation Therapy (RT) treatment planning (Lyman–Kutcher–Burman (LKB) model).',
        'long'  => <<<'HTML'
<p>
Lyman’s model was originally proposed by Lyman in 1985 and later extended by Kutcher and Burman to account for non-uniform dose distributions, making it applicable to modern Radiation Therapy (RT) treatment planning (Lyman–Kutcher–Burman (LKB) model).
</p>

<h2>Tolerance dose and irradiated volume</h2>

<p>
The first equation proposed by Lyman describes the relationship between the tolerance dose of an organ at risk and the fraction of that organ that is irradiated:
</p>

<div class="formula">\[ TD(V) = TD(1) \cdot V^{-n} \]</div>

<ul>
    <li><strong>TD(V)</strong> represents the tolerance dose corresponding to a specific irradiated fraction of the organ.</li>
    <li><strong>TD(1)</strong> denotes the tolerance dose when the entire organ is uniformly irradiated.</li>
    <li><strong>V</strong> represents the irradiated volume fraction, ranging from 0 to 1.</li>
    <li><strong>n</strong> describes the volume effect on tissue response to radiation. Values of <em>n</em> close to 0 indicate that the organ behaves like a serial structure, where damage to a small volume may be sufficient to produce a complication. Values close to 1 indicate behaviour typical of parallel organs, where toxicity depends mainly on the fraction of the organ irradiated.</li>
</ul>

<p>
This equation reflects one of the fundamental principles of radiobiology: the radiation tolerance of an organ depends on the dose delivered and the volume of tissue irradiated. In general, when a small portion of an organ is exposed to radiation, that tissue can tolerate considerably higher doses than would be possible if the entire organ were irradiated. Consequently, the tolerance dose decreases as the irradiated volume increases. The <em>n</em>-parameter mathematically characterises this behaviour by distinguishing between serial organs, in which irradiation of a small volume may lead to severe functional damage, and parallel organs, whose tolerance depends primarily on the overall fraction of the organ irradiated.
</p>

<h2>Comparing the delivered dose with the tolerance dose</h2>

<p>
Lyman proposed a second equation to compare this tolerance dose with the actual dose delivered during treatment:
</p>

<div class="formula">\[ t = \frac{D - TD_{50}(V)}{m \cdot TD_{50}(V)} \]</div>

<ul>
    <li><strong>D</strong> represents the delivered radiation dose.</li>
    <li><strong>TD<sub>50</sub>(V)</strong> is the tolerance dose associated with a 50% probability of complication for the irradiated volume. It reflects the intrinsic radiosensitivity of the tissue.</li>
    <li><strong>m</strong> defines the slope of the dose–response curve around the tolerance dose. A small value of <em>m</em> produces a steep curve, meaning that a small increase in dose results in a rapid increase in complication probability.</li>
</ul>

<p>
The variable <em>t</em> quantifies the difference between the delivered dose and the tissue tolerance dose. This parameter serves as the basis for the probabilistic calculation of normal tissue complications proposed by Lyman.
</p>

<ul>
    <li><strong>t &lt; 0</strong> indicates that the delivered dose is below the tolerance threshold, suggesting a relatively low risk of complications.</li>
    <li><strong>t = 0</strong> indicates the delivered dose is equal to TD<sub>50</sub>.</li>
    <li><strong>t &gt; 0</strong> indicates that the delivered dose exceeds the tissue tolerance, resulting in a progressively increasing probability of radiation-induced toxicity.</li>
</ul>

<h2>From t to a complication probability</h2>

<p>
The probability of developing a radiation-induced complication (NTCP) is then determined using the cumulative normal distribution:
</p>

<div class="formula">\[ NTCP = \frac{1}{\sqrt{2\pi}} \int_{-\infty}^{\,t} e^{-x^{2}/2} \, dx \]</div>

<p>
This function converts the value of <em>t</em> into a probability ranging from 0 to 1. The resulting dose-response relationship follows a sigmoid curve, which is characteristic of many biological responses to radiation. At doses well below the tissue tolerance, the probability of complication remains very low. At doses substantially higher than the tolerance dose, the curve gradually approaches a plateau, indicating that the probability of complication is close to 100%.
</p>
HTML,
    ],

    // ------------------------------------------------------------- Poisson
    'poisson' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ----------------------------------------------------------- Seriality
    'seriality' => [
        'short' => 'NTCP model of Kallman, Agren and Brahme that combines the dose-response of the organ\'s Functional Subunits with its functional architecture, described along a continuum from purely serial to purely parallel by the relative seriality parameter s.',
        'long'  => <<<'HTML'
<p>
The Relative Seriality Model is a Normal Tissue Complication Probability (NTCP) model that estimates the probability of radiation-induced complications in normal tissues considering the heterogeneous dose distribution, the biological response of functional subunits and the structural organisation of the irradiated organ. Unlike the Lyman&ndash;Kutcher&ndash;Burman (LKB) model, which primarily describes the influence of the irradiated volume through an empirical parameter, the Relative Seriality Model incorporates the functional architecture of organs, recognising that different tissues exhibit varying degrees of serial or parallel behaviour. By incorporating organ structure explicitly by means of the seriality parameter, it provides a more biologically realistic description of tissue organisation.
</p>

<h2>Biological basis</h2>

<p>
The model was originally proposed by K&auml;llman, &Aring;gren and Brahme in the early 1990s to provide a biologically based description of normal tissue response to radiation. The biological basis of the Relative Seriality Model lies in the observation that the response of normal tissues to radiation depends not only on the absorbed dose but also on the internal organisation of the organ. The model assumes that the organ is composed of several Functional Subunits (FSUs), each contributing to the overall function of the tissue, i.e., each FSU can perform a specific physiological function. The overall function of an organ depends on the survival of these FSU after irradiation. If too many are damaged, the organ may lose its ability to function correctly, leading to clinically observable complications.
</p>

<h2>Serial and parallel organs</h2>

<p>
The relationship between FSU damage and organ failure differs among tissues because organs are organised in different ways. In serial organs, such as the spinal cord, the FSUs are arranged sequentially. Damage to only a small number of critical FSUs may interrupt the function of the entire organ, resulting in severe complications. Consequently, the probability of complication depends mainly on the regions irradiated with high dose. In contrast, parallel organs, such as the lungs, consist of functional subunits operating independently. The organ can continue to function even when some subunits are destroyed, provided that a sufficient proportion remains intact. Therefore, the probability of complications depends primarily on the total volume of tissue irradiated rather than on isolated high-dose regions.
</p>

<p>
Most organs do not behave as purely serial or purely parallel structures but instead exhibit characteristics of both. To account for this biological diversity, the Relative Seriality Model introduces the concept of relative seriality, allowing each organ to be described along a continuum between these two extremes. Unlike empirical NTCP models, this approach explicitly incorporates organ architecture into the prediction of radiation-induced toxicity, providing a stronger biological foundation for modelling normal tissue response.
</p>

<h2>From the dose distribution to the complication probability</h2>

<p>
The Relative Seriality Model begins with the analysis of the organ's 3D dose distribution or Dose&ndash;Volume Histogram (DVH), which describes the distribution of radiation dose throughout the irradiated tissue. As the delivered dose is generally heterogeneous, the organ is divided into small subvolumes or voxels each receiving a certain radiation dose. Each voxel is assumed to contain a population of FSUs. For every voxel or dose level, the probability of damaging the corresponding FSUs is calculated, for instance, using a dose&ndash;response relationship derived from Poisson statistics, using the expression:
</p>

<div class="formula">\[ P_{i} = \exp\left\{ -N_{0} \, \exp\left[ -\frac{D_{i}}{D_{50}} \left( e\gamma - \ln\ln 2 \right) \right] \right\} \]</div>

<ul>
    <li><strong>N<sub>0</sub></strong> is the number of functional subunits for healthy tissues;</li>
    <li><strong>D<sub>50</sub></strong> is the dose that causes a 50% probability of response;</li>
    <li><strong>&gamma;</strong> is the maximum normalised dose response gradient;</li>
    <li><strong>D<sub>i</sub></strong> is the dose delivered to voxel <em>i</em>.</li>
</ul>

<p>
This probability reflects the likelihood that irradiation at a particular dose will cause local functional impairment. Because all irradiated subvolumes contribute to the overall function of the organ, the local probabilities of injury are subsequently combined according to the organ's degree of relative seriality, i.e., the individual probabilities for each voxel are combined according to the Relative Seriality Model given by:
</p>

<div class="formula">\[ NTCP = \left[ 1 - \prod_{i} \left( 1 - P_{i}^{\,s} \right)^{v_{i}} \right]^{1/s} \]</div>

<ul>
    <li><strong>P<sub>i</sub></strong> is the probability of injury in subvolume <em>i</em>, using in this case the Poisson Model;</li>
    <li><strong>v<sub>i</sub></strong> is the fractional volume of the organ that is irradiated with dose D<sub>i</sub>;</li>
    <li><strong>s</strong> is the relative seriality parameter.</li>
</ul>

<p>
The parameter <em>s</em> is one of the most important characteristics of the model because it describes the functional organisation of the organ. When <em>s</em> assumes large values, the organ behaves predominantly as a serial structure, meaning that damage to a relatively small, irradiated region may compromise the function of the entire organ. Conversely, when <em>s</em> approaches zero, the organ exhibits predominantly parallel behaviour, requiring damage to a much larger fraction of the tissue before clinically significant complications occur. Intermediate values of <em>s</em> describe organs presenting mixed serial-parallel behaviour, allowing the model to represent a broad range of anatomical structures encountered in clinical RT.
</p>

<h2>Strengths</h2>

<p>
The incorporation of the biological architecture of the organs through the relative seriality parameter, allowing a description from purely serial up to purely parallel structures, is one of the model principal strengths. This provides a more realistic representation of normal tissue organisation than models relying solely on empirical volume parameters. Another important advantage is the biological interpretation of tissue response in terms of FSUs. By assuming that organ function depends on the survival of these elementary functional units, the model establishes a direct relationship between radiation-induced cellular damage and clinical toxicity. The incorporation of Poisson statistics further strengthens this biological foundation by describing the probability of FSU inactivation using well-established probabilistic principles.
</p>

<h2>Limitations</h2>

<p>
One of the principal challenges related to the Relative Seriality Model concerns the estimation of the relative seriality parameter <em>s</em>, whose value is obtained by fitting the model to clinical outcome data. Reported values of <em>s</em> may vary between different studies because of differences in patient populations, treatment techniques, toxicity scoring systems and follow-up periods. Another limitation is the assumption that the FSUs behave independently. Interactions between neighbouring tissues, vascular damage, inflammatory responses and tissue repair mechanisms may influence radiation-induced toxicity in ways that are not fully represented by the model. Although the concept of organ seriality provides a biologically meaningful description of tissue organisation, many organs exhibit complex anatomical structures that cannot be completely characterised by a single seriality parameter. Therefore, the model may oversimplify the functional behaviour of certain tissues presenting heterogeneous internal architecture.
</p>

<p>
Although newer predictive models have emerged in recent years, the Relative Seriality Model remains an important reference in radiobiological modelling and continues to be widely used in research and biological treatment plan evaluation and optimization because of its strong biological foundation and flexibility.
</p>
HTML,
        'references' => [
            '<a href="https://doi.org/10.1080/09553009214552071" target="_blank" rel="noopener noreferrer">Källman et al, 1992</a>',
        ],
    ],

    // ------------------------------------------------------- Karlsson-Lax
    'karlsson-lax' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ----------------------------------------------------- Critical volume
    'critical volume' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ---------------------------------------------------------------- LEUD
    'leud' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ----------------------------------------------------------- Logit EUD
    'logit eud' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // --------------------------------------------------------------- Logit
    'logit' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ------------------------------------------------------------ Logistic
    'logistic' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // -------------------------------------------------------- Log-logistic
    'log logistic' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // -------------------------------------------------------------- Probit
    'probit' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // -------------------------------------------------------- Parallel FSU
    'parallel fsu' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ------------------------------------------------------ Dose threshold
    'dose threshold' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

    // ----------------------------------------------------------- Mean dose
    'mean dose' => [
        'short' => '',
        'long'  => <<<'HTML'

HTML,
    ],

];

/*
 * Alternative spellings found in the database, mapped to the key used above,
 * so the same text is reused instead of being written twice.
 */
$MODEL_DESCRIPTION_ALIASES = [
    'logit-eud'              => 'logit eud',
    'log-logistic'           => 'log logistic',
    'dose treshold'          => 'dose threshold',   // spelling used in some imports
    'lyman-kutcher-burman'   => 'lkb',
    'relative seriality'     => 'seriality',
    'karlsson lax'           => 'karlsson-lax',
];

/**
 * Normalise a model name so that case, dashes (-, en dash, em dash),
 * underscores and double spaces never break the lookup.
 */
function modelDescriptionKey(?string $name): string {
    $key = strtolower(trim((string)$name));
    $key = str_replace(["\xE2\x80\x93", "\xE2\x80\x94", "\xE2\x88\x92", '-', '_'], ' ', $key); // – — − - _
    $key = preg_replace('/\s+/', ' ', $key);
    return trim($key);
}

function modelDisplayName(?string $name): string {
    $key = modelDescriptionKey($name);
    if ($key === 'lkb') return 'Lyman-Kutcher-Burman';
    if ($key === 'glkb') return 'generalized Lyman-Kutcher-Burman';
    return (string)$name;
}

/*
 * Display order of the models: these ones first, in this order (keys of
 * $MODEL_DESCRIPTIONS), then every other model in alphabetical order.
 */
$MODEL_DISPLAY_ORDER = ['lyman', 'lkb', 'glkb', 'seriality'];

/** Position of a model in $MODEL_DISPLAY_ORDER, or null when it is not listed there. */
function modelDisplayRank(?string $name): ?int {
    global $MODEL_DISPLAY_ORDER, $MODEL_DESCRIPTION_ALIASES;

    $key = modelDescriptionKey($name);
    foreach ($MODEL_DESCRIPTION_ALIASES as $alias => $target) {
        if (modelDescriptionKey($alias) === $key) {
            $key = modelDescriptionKey($target);
            break;
        }
    }
    foreach ($MODEL_DISPLAY_ORDER as $i => $ordered) {
        if (modelDescriptionKey($ordered) === $key) return $i;
    }
    return null;
}

/** usort() callback: models of $MODEL_DISPLAY_ORDER first, the rest alphabetically. */
function compareModelNames(?string $a, ?string $b): int {
    $rankA = modelDisplayRank($a);
    $rankB = modelDisplayRank($b);
    if ($rankA !== null || $rankB !== null) {
        if ($rankA === null) return 1;
        if ($rankB === null) return -1;
        return $rankA <=> $rankB;
    }
    return strcasecmp((string)$a, (string)$b);
}

/**
 * Return ['short' => ..., 'long' => ...] for a model name, or null when the
 * model has no entry yet / has been left empty in $MODEL_DESCRIPTIONS.
 */
function modelDescription(?string $name): ?array {
    global $MODEL_DESCRIPTIONS, $MODEL_DESCRIPTION_ALIASES;

    $key = modelDescriptionKey($name);
    if ($key === '') return null;

    // aliases are stored with the same normalisation as the main keys
    foreach ($MODEL_DESCRIPTION_ALIASES as $alias => $target) {
        if (modelDescriptionKey($alias) === $key) {
            $key = modelDescriptionKey($target);
            break;
        }
    }

    foreach ($MODEL_DESCRIPTIONS as $rawKey => $entry) {
        if (modelDescriptionKey($rawKey) !== $key) continue;

        $short = trim($entry['short'] ?? '');
        $long  = trim($entry['long']  ?? '');
        if ($short === '' && $long === '') return null;   // entry not filled in yet

        $references = [];
        foreach ((array)($entry['references'] ?? []) as $reference) {
            $reference = trim($reference);
            if ($reference !== '') $references[] = $reference;
        }

        return ['short' => $short, 'long' => $long, 'references' => $references];
    }
    return null;
}

/**
 * References of one model, as ready-to-print HTML fragments: the reference stored in
 * the database and description entry. Shared by models_available.php (the collapsed list) and
 * model_description.php (the References box of the details page).
 *
 * @param array      $model row of ref_model, for nameReference / linkReference
 * @param array|null $desc  result of modelDescription() for that same model
 */
function modelReferenceItems(array $model, ?array $desc = null): array {
    $items = [];

    $name = trim((string)($model['nameReference'] ?? ''));
    if ($name !== '') {
        $text = htmlspecialchars($name);
        $link = trim((string)($model['linkReference'] ?? ''));
        $items[] = $link !== ''
            ? '<a href="' . htmlspecialchars($link) . '" target="_blank" rel="noopener noreferrer">' . $text . '</a>'
            : $text;
    }

    foreach (($desc['references'] ?? []) as $reference) {
        $reference = trim($reference);
        if ($reference !== '') $items[] = $reference;
    }

    return $items;
}
