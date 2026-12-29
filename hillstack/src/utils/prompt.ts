const SEPARATOR = '=====';

/**
 * Checks that a prompt has the parts and placeholders its task fills in. The importers use
 * Python's str.format, where any other brace makes every run fail. Returns the problem, or
 * null if there is none.
 */
export function findPromptProblem(
	prompt: string,
	expectedParts: string[][],
): string | null {
	const parts = prompt.split(SEPARATOR);

	if (parts.length !== expectedParts.length) {
		return expectedParts.length === 1
			? `The prompt can't contain "${SEPARATOR}".`
			: `The prompt needs ${expectedParts.length} parts, separated by "${SEPARATOR}".`;
	}

	for (const [index, expected] of expectedParts.entries()) {
		const where = parts.length > 1 ? ` in part ${index + 1}` : '';
		// Doubled braces are how str.format writes a single one
		const text = (parts[index] ?? '').replace(/\{\{|\}\}/g, '');
		const found = new Set<string>();
		const rest = text.replace(/\{([^{}]*)\}/g, (_, name: string) => {
			found.add(name);
			return '';
		});

		const missing = expected.find((name) => !found.has(name));
		if (missing) return `{${missing}} is missing${where}.`;

		const unknown = [...found].find((name) => !expected.includes(name));
		if (unknown !== undefined) {
			return `{${unknown}} is not something this task fills in${where}. Write {{ and }} for normal braces.`;
		}

		if (/[{}]/.test(rest)) {
			return `There is a single brace${where}. Write {{ and }} for normal braces.`;
		}
	}

	return null;
}

/** 0.2.1 becomes 0.2.2 */
export function nextVersion(version: string | undefined): string {
	const match = version?.match(/^(.*?)(\d+)$/);

	return match ? `${match[1]}${Number(match[2]) + 1}` : '0.1.0';
}
