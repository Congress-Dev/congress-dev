// References within US Code text, as links read from the official XML

const CITE_TAGS = /<\/?usccite\b[^>]*>/g;

/** content_str has tags of guessed references, which the link positions don't count */
export function removeCiteTags(text) {
    return (text || "").replace(CITE_TAGS, "");
}

/**
 * The text cut into pieces, those that are references having the identifier that they
 * refer to. The links are [start, end, ident] in order.
 */
export function splitByLinks(text, links) {
    const plain = removeCiteTags(text);
    const pieces = [];
    let done = 0;
    for (const [start, end, ident] of links) {
        if (start < done || end <= start || end > plain.length) {
            continue;
        }
        pieces.push({ text: plain.slice(done, start) });
        pieces.push({ text: plain.slice(start, end), ident });
        done = end;
    }
    pieces.push({ text: plain.slice(done) });
    return pieces.filter((piece) => piece.text);
}

/**
 * The page of a reference: the title and section, if any, and the identifier to scroll
 * to if it is part of a section. null for what there is no page for, such as the
 * appendices, whose section numbers are not unique within a title.
 */
export function parseUSCIdent(ident) {
    const match = /^\/us\/usc\/t(\d+)(\/.*)?$/.exec(ident);
    if (!match) {
        return null;
    }
    const [, number, rest = ""] = match;
    const [, section, within] = /^\/s([^/]+)(\/.*)?$/.exec(rest) || [];
    return {
        title: number.padStart(2, "0"),
        section,
        anchor: within ? ident : undefined,
    };
}
