const COMBINING_MARKS = /\p{Mn}/gu
const WORD_SEPARATORS = /[^\p{L}\p{N}]+/gu

const STOP_WORDS = new Set([
  'the',
  'and',
  'for',
  'with',
  'from',
  'that',
  'this',
  'are',
  'not',
  'you',
  'your',
  'all',
  'one',
  'can',
  'has',
  'how',
  'what',
  'who',
  'which',
  'where',
  'when',
  'been',
  'have',
  'such',
  'into',
  'each',
  'more',
  'most',
  'other',
  'about',
  'only',
  'than',
  'then',
  'them',
  'they',
  'their',
  'there',
  'these',
  'those',
  'will',
  'would',
  'could',
  'should',
  'may',
  'use',
  'used',
  'uses',
  'new',
  'own',
  'set',
  'per',
])

export type PageSearchCandidate = {
  label: string
  description?: string | undefined
  route: string
  keywords?: readonly string[] | undefined
}

/**
 * Strip accents, lowercase, and fold punctuation into single spaces so local
 * navigation matching handles hyphens, accents, and extra spacing uniformly.
 */
export function normalizeSearchText(text: string): string {
  return text
    .normalize('NFKD')
    .replaceAll(COMBINING_MARKS, '')
    .toLowerCase()
    .replaceAll(WORD_SEPARATORS, ' ')
    .trim()
}

function splitTokens(normalized: string): string[] {
  return normalized.length === 0 ? [] : normalized.split(' ')
}

/**
 * Bounded Damerau-Levenshtein (optimal string alignment) distance check: treats
 * insertion, deletion, substitution, and adjacent transposition each as one edit.
 */
export function damerauWithin(a: string, b: string, maxEdits: number): boolean {
  if (maxEdits <= 0) return a === b
  if (Math.abs(a.length - b.length) > maxEdits) return false
  if (a === b) return true

  const m = a.length
  const n = b.length
  let prevPrev = Array.from({ length: n + 1 }, () => 0)
  let prev = Array.from({ length: n + 1 }, (_, index) => index)

  for (let i = 1; i <= m; i += 1) {
    const curr = Array.from({ length: n + 1 }, () => maxEdits + 1)
    curr[0] = i
    let rowMin = i
    const aChar = a[i - 1]
    const aPrev = i > 1 ? a[i - 2] : undefined

    for (let j = 1; j <= n; j += 1) {
      const bChar = b[j - 1]
      const cost = aChar === bChar ? 0 : 1
      let best = Math.min(
        (prev[j] ?? maxEdits + 1) + 1,
        (curr[j - 1] ?? maxEdits + 1) + 1,
        (prev[j - 1] ?? maxEdits + 1) + cost,
      )
      if (i > 1 && j > 1 && aChar === b[j - 2] && aPrev === bChar) {
        const transpose = (prevPrev[j - 2] ?? maxEdits + 1) + 1
        if (transpose < best) best = transpose
      }
      curr[j] = best
      if (best < rowMin) rowMin = best
    }

    if (rowMin > maxEdits) return false
    prevPrev = prev
    prev = curr
  }

  return (prev[n] ?? maxEdits + 1) <= maxEdits
}

function allTokensPrefixMatch(
  queryTokens: readonly string[],
  candidateTokens: readonly string[],
): boolean {
  if (queryTokens.length === 0 || candidateTokens.length === 0) return false
  return queryTokens.every((qtok) => candidateTokens.some((ctok) => ctok.startsWith(qtok)))
}

function tokenTypoScore(qtok: string, ctok: string): number | null {
  if (ctok.startsWith(qtok)) return 0
  // Avoid fuzzy collisions on short targets ("add", "host") and short 4-char non-prefix tokens.
  if (ctok.length < 5) return null
  const allowFourCharPrefix = qtok.length === 4 && qtok[0] === ctok[0]
  if (qtok.length < 5 && !allowFourCharPrefix) return null
  const maxEdits = qtok.length <= 6 ? 1 : 2
  if (damerauWithin(qtok, ctok, maxEdits)) return 1
  if (
    qtok.length >= 5 &&
    qtok[0] === ctok[0] &&
    ctok.length > qtok.length &&
    damerauWithin(qtok, ctok.slice(0, qtok.length), maxEdits)
  ) {
    return 1
  }
  return null
}

function tokensFuzzyPenalty(
  queryTokens: readonly string[],
  candidateTokens: readonly string[],
): number | null {
  if (queryTokens.length === 0 || candidateTokens.length === 0) return null
  if (queryTokens.some((tok) => tok.length < 2)) return null
  let edits = 0
  for (const qtok of queryTokens) {
    let best: number | null = null
    for (const ctok of candidateTokens) {
      const score = tokenTypoScore(qtok, ctok)
      if (score !== null && (best === null || score < best)) best = score
    }
    if (best === null) return null
    edits += best
  }
  return edits
}

/**
 * Rank a navigation/settings destination against the reader's query. Lower scores
 * indicate stronger matches; `null` indicates no match.
 */
export function scorePageCandidate(query: string, candidate: PageSearchCandidate): number | null {
  const normQuery = normalizeSearchText(query)
  if (normQuery.length === 0) return null
  const compactQuery = normQuery.replaceAll(' ', '')
  const queryTokens = splitTokens(normQuery)

  const normLabel = normalizeSearchText(candidate.label)
  const compactLabel = normLabel.replaceAll(' ', '')
  const labelTokens = splitTokens(normLabel)

  const normKeywords = (candidate.keywords ?? [])
    .map(normalizeSearchText)
    .filter((value) => value.length > 0)
  const keywordTokenLists = normKeywords.map(splitTokens)
  const keywordTokens = keywordTokenLists.flat()
  const singleWordKeywordTokens = keywordTokenLists.filter((tokens) => tokens.length === 1).flat()
  const labelAndKeywordTokens = [...labelTokens, ...keywordTokens]
  const singleTokenKeywordTargets = [...labelTokens, ...singleWordKeywordTokens]

  const routeTokens = splitTokens(normalizeSearchText(candidate.route))

  const hasStopwordLead = queryTokens[0] !== undefined && STOP_WORDS.has(queryTokens[0])

  // Tier 0: exact match on label or keyword (including compact multi-word phrases like "startpage").
  if (normLabel === normQuery || compactLabel === compactQuery) return 0
  if (
    normKeywords.some(
      (keyword) => keyword === normQuery || keyword.replaceAll(' ', '') === compactQuery,
    )
  ) {
    return 1
  }

  // Tier 1: prefix match on label or keyword. Single-token queries match multi-word
  // phrases only on a complete word so 4-char media prefixes like "star" do not match "start page".
  if (normLabel.startsWith(normQuery)) return 10
  if (queryTokens.length === 1 && compactLabel.startsWith(compactQuery)) return 12
  if (
    !hasStopwordLead &&
    normKeywords.some((keyword, index) => {
      const tokens = keywordTokenLists[index] ?? []
      if (tokens.length > 1 && queryTokens.length === 1) {
        return tokens.includes(normQuery)
      }
      return keyword.startsWith(normQuery)
    })
  ) {
    return 15
  }

  // Tier 2: multi-word acronym ("mm" -> Media management) or all query tokens matching word starts.
  if (queryTokens.length === 1 && compactQuery.length >= 2 && labelTokens.length >= 2) {
    const initials = labelTokens.map((token) => token[0] ?? '').join('')
    if (initials.startsWith(compactQuery)) return 20
  }
  if (allTokensPrefixMatch(queryTokens, labelTokens)) return 22
  if (
    !hasStopwordLead &&
    allTokensPrefixMatch(
      queryTokens,
      queryTokens.length === 1 ? singleTokenKeywordTargets : labelAndKeywordTokens,
    )
  ) {
    return 25
  }

  // Tier 3: mid-word substring match requires >= 5 chars; route paths match word prefixes (>= 3 chars).
  if (compactQuery.length >= 5) {
    if (normLabel.includes(normQuery) || compactLabel.includes(compactQuery)) return 30
    if (normKeywords.some((keyword) => keyword.includes(normQuery))) return 32
  }
  if (compactQuery.length >= 3 && allTokensPrefixMatch(queryTokens, routeTokens)) return 35

  // Tier 4: description word-prefix match only for meaningful >= 4-char tokens.
  if (candidate.description !== undefined && queryTokens.every((tok) => tok.length >= 3)) {
    const meaningfulTokens = queryTokens.filter((tok) => !STOP_WORDS.has(tok))
    if (meaningfulTokens.length > 0 && meaningfulTokens.every((tok) => tok.length >= 4)) {
      const descriptionTokens = splitTokens(normalizeSearchText(candidate.description))
      if (allTokensPrefixMatch(meaningfulTokens, descriptionTokens)) return 40
    }
  }

  // Tier 5: typo-tolerant match across label/keyword tokens (>= 5-char targets or 4-char prefixes).
  const labelPenalty = tokensFuzzyPenalty(queryTokens, labelTokens)
  if (labelPenalty !== null) return 50 + labelPenalty
  if (!hasStopwordLead) {
    const combinedPenalty = tokensFuzzyPenalty(
      queryTokens,
      queryTokens.length === 1 ? singleTokenKeywordTargets : labelAndKeywordTokens,
    )
    if (combinedPenalty !== null) return 55 + combinedPenalty
  }

  return null
}
