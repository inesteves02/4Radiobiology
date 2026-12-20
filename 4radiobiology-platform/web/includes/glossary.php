<?php
/**
 * Glossary data used by glossary.php.
 *
 * The terms live in the `glossary` table (db/glossary.sql), which is imported
 * from data/Glossario_total_bcf.csv by scripts/import_glossary.py. This file only reads
 * that table and shapes it into the A-to-Z panels of the page.
 */

// bucket for terms that do not start with a latin letter (α/β ratio, γ37, ...)
const GLOSSARY_OTHER_KEY = '#';

/**
 * trim() that also drops the non-breaking spaces the CSV exports carry: a cell
 * holding nothing but one of those has to count as empty, or the term would get
 * a "Read more" button that reveals nothing.
 */
function glossaryTrim($text)
{
    return preg_replace('/^[\s\x{00A0}]+|[\s\x{00A0}]+$/u', '', (string) $text);
}

/**
 * Remove the "Read More..." marker the CSV uses to show where a definition was
 * cut. The rest of the sentence is in the ReadMore column, so the marker itself
 * must never reach the page: the "Read more" button takes its place.
 */
function glossaryStripReadMoreMarker($text)
{
    $text = preg_replace('/[\s,;:]*read\s*more\s*[.…?]*\s*$/iu', '', (string) $text);
    return glossaryTrim($text);
}

/**
 * id / href of the panel of a letter. The "#" bucket gets a plain word so the
 * anchor stays a valid, unescaped fragment.
 */
function glossaryAnchorId($letter)
{
    return 'az-' . ($letter === GLOSSARY_OTHER_KEY ? 'other' : $letter);
}

/**
 * Letter a term is filed under: its first character, or "#" when that is not
 * a letter of the alphabet (digits and greek letters).
 */
function glossaryLetter($term)
{
    $first = mb_strtoupper(mb_substr(glossaryTrim($term), 0, 1, 'UTF-8'), 'UTF-8');
    return preg_match('/^[A-Z]$/', $first) ? $first : GLOSSARY_OTHER_KEY;
}

/**
 * Key used to sort the terms inside a panel: case-insensitive, and ignoring the
 * punctuation some terms start with, so "50-cell cut-off" sorts on "50".
 */
function glossarySortKey($term)
{
    $key = mb_strtolower(glossaryTrim($term), 'UTF-8');
    return preg_replace('/^[^\p{L}\p{N}]+/u', '', $key);
}

/**
 * Every visible term, grouped by letter and sorted alphabetically.
 *
 * @return array<string, array<int, array{term: string, definition: string, readMore: string}>>
 */
function glossaryGroups(PDO $pdo)
{
    $sql = 'SELECT `term`, `definition`, `readMore`
            FROM `glossary`
            WHERE `visible` = 1';
    $rows = $pdo->query($sql)->fetchAll();

    // the CSV holds a few terms twice (e.g. "Dose fractionation"); keep the
    // entry that carries the most text so the page never lists the same term twice
    $terms = [];
    foreach ($rows as $row) {
        $term = glossaryTrim($row['term']);
        if ($term === '') {
            continue;
        }

        $entry = [
            'term'       => $term,
            'definition' => glossaryStripReadMoreMarker($row['definition']),
            // '' unless the ReadMore column really holds text: glossary.php prints
            // the "Read more" button only when this is non-empty
            'readMore'   => glossaryTrim($row['readMore']),
        ];

        $key = mb_strtolower($term, 'UTF-8');
        if (isset($terms[$key])) {
            $existing = $terms[$key];
            $current  = mb_strlen($entry['definition'] . $entry['readMore'], 'UTF-8');
            $previous = mb_strlen($existing['definition'] . $existing['readMore'], 'UTF-8');
            if ($current <= $previous) {
                continue;
            }
        }
        $terms[$key] = $entry;
    }

    usort($terms, function ($a, $b) {
        return strcmp(glossarySortKey($a['term']), glossarySortKey($b['term']));
    });

    $groups = [];
    foreach ($terms as $entry) {
        $groups[glossaryLetter($entry['term'])][] = $entry;
    }

    // letters first (A, B, C...), the "#" bucket last
    uksort($groups, function ($a, $b) {
        if ($a === GLOSSARY_OTHER_KEY || $b === GLOSSARY_OTHER_KEY) {
            return $a === GLOSSARY_OTHER_KEY ? 1 : -1;
        }
        return strcmp($a, $b);
    });

    return $groups;
}
