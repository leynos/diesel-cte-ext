//! Reads the root manifest's `[features]` table without a TOML dependency.
//!
//! The harness is deliberately dependency-free, and the only manifest contract
//! it needs is the exact `default` feature list. Searching the whole file for a
//! literal would also match a comment, and would not notice an extra feature in
//! the real list, so this module parses the table and its array value.

/// A Cargo manifest whose `[features]` table is inspected.
pub(crate) struct Manifest<'a> {
    text: &'a str,
}

impl<'a> Manifest<'a> {
    /// Wraps manifest text for inspection.
    pub(crate) const fn new(text: &'a str) -> Self {
        Self { text }
    }

    /// Returns the exact `default` feature list declared by the manifest.
    ///
    /// # Errors
    ///
    /// Returns a description when the manifest has no `features` table, no
    /// `default` key in that table, or a value that is not an array of strings.
    pub(crate) fn default_features(&self) -> Result<Vec<String>, String> {
        let lines = self.features_section()?;
        let value = default_assignment(&lines)?;
        parse_string_array(&value)
    }

    /// Returns the comment-stripped lines of the `[features]` table.
    fn features_section(&self) -> Result<Vec<String>, String> {
        let mut lines = Vec::new();
        let mut in_features = false;
        for raw in self.text.lines() {
            let line = strip_comment(raw);
            let trimmed = line.trim();
            if trimmed.starts_with('[') && trimmed.ends_with(']') {
                in_features = &trimmed[1..trimmed.len() - 1] == "features";
                continue;
            }
            if in_features {
                lines.push(line.to_owned());
            }
        }
        if lines.iter().all(|line| line.trim().is_empty()) {
            return Err("manifest has no [features] table".to_owned());
        }
        Ok(lines)
    }
}

/// Returns the raw value assigned to `default` in the feature table.
fn default_assignment(lines: &[String]) -> Result<String, String> {
    let mut value = String::new();
    let mut collecting = false;
    for line in lines {
        if !collecting {
            let trimmed = line.trim_start();
            let Some(rest) = trimmed.strip_prefix("default") else {
                continue;
            };
            let Some(rest) = rest.trim_start().strip_prefix('=') else {
                continue;
            };
            collecting = true;
            value.push_str(rest.trim());
        } else {
            value.push(' ');
            value.push_str(line.trim());
        }
        if bracket_balance(&value) == 0 {
            return Ok(value);
        }
    }
    if collecting {
        Err("default feature list is not closed".to_owned())
    } else {
        Err("manifest [features] table has no default key".to_owned())
    }
}

/// Calls `visit` for each character that is outside a quoted string.
///
/// TOML comments and structural characters inside a string are data, so the
/// scanner tracks quoted strings and their backslash escapes once for every
/// caller.
fn for_each_unquoted(value: &str, mut visit: impl FnMut(usize, char)) {
    let mut in_string = false;
    let mut escaped = false;
    for (index, character) in value.char_indices() {
        if escaped {
            escaped = false;
        } else if character == '\\' && in_string {
            escaped = true;
        } else if character == '"' {
            in_string = !in_string;
        } else if !in_string {
            visit(index, character);
        }
    }
}

/// Removes a trailing `#` comment that is outside a quoted string.
fn strip_comment(line: &str) -> &str {
    let mut end = line.len();
    for_each_unquoted(line, |index, character| {
        if character == '#' && end == line.len() {
            end = index;
        }
    });
    &line[..end]
}

/// Counts unclosed square brackets outside quoted strings.
fn bracket_balance(value: &str) -> i32 {
    let mut balance = 0;
    for_each_unquoted(value, |_, character| match character {
        '[' => balance += 1,
        ']' => balance -= 1,
        _ => {}
    });
    balance
}

/// Parses `["one", "two"]` into its string elements.
fn parse_string_array(value: &str) -> Result<Vec<String>, String> {
    let mut characters = value.chars().peekable();
    skip_whitespace(&mut characters);
    expect(&mut characters, '[')?;
    let mut items = Vec::new();
    loop {
        skip_whitespace(&mut characters);
        match characters.peek() {
            Some(']') => {
                characters.next();
                break;
            }
            Some('"') => items.push(parse_quoted(&mut characters)?),
            Some(other) => {
                return Err(format!("unexpected {other:?} in the default feature list"));
            }
            None => return Err("default feature list is not closed".to_owned()),
        }
        skip_whitespace(&mut characters);
        match characters.peek() {
            Some(',') => {
                characters.next();
            }
            Some(']') => {
                characters.next();
                break;
            }
            Some(other) => {
                return Err(format!(
                    "expected ',' or ']' after a feature, found {other:?}"
                ));
            }
            None => return Err("default feature list is not closed".to_owned()),
        }
    }
    skip_whitespace(&mut characters);
    if characters.next().is_some() {
        return Err("trailing text after the default feature list".to_owned());
    }
    Ok(items)
}

/// Consumes whitespace.
fn skip_whitespace(characters: &mut std::iter::Peekable<std::str::Chars<'_>>) {
    while characters
        .peek()
        .is_some_and(|character| character.is_whitespace())
    {
        characters.next();
    }
}

/// Consumes one expected character.
fn expect(
    characters: &mut std::iter::Peekable<std::str::Chars<'_>>,
    expected: char,
) -> Result<(), String> {
    match characters.next() {
        Some(actual) if actual == expected => Ok(()),
        Some(actual) => Err(format!("expected {expected:?}, found {actual:?}")),
        None => Err(format!("expected {expected:?}, found end of value")),
    }
}

/// Parses one double-quoted string, honouring escaped quotes.
fn parse_quoted(
    characters: &mut std::iter::Peekable<std::str::Chars<'_>>,
) -> Result<String, String> {
    expect(characters, '"')?;
    let mut item = String::new();
    let mut escaped = false;
    for character in characters.by_ref() {
        if escaped {
            item.push(character);
            escaped = false;
            continue;
        }
        match character {
            '\\' => escaped = true,
            '"' => return Ok(item),
            _ => item.push(character),
        }
    }
    Err("unterminated string in the default feature list".to_owned())
}

#[cfg(test)]
mod tests {
    //! Parser tests for the manifest feature table.

    use proptest::prelude::*;

    use super::*;

    /// A manifest whose real default list differs from a comment's text.
    const COMMENTED: &str = concat!(
        "[package]\n",
        "name = \"probe\"\n",
        "\n",
        "[features]\n",
        "# default = [\"sqlite\", \"postgres\"]\n",
        "default = [\"sqlite\", \"postgres\", \"async\"]\n",
        "sqlite = []\n",
    );

    #[test]
    fn parses_the_default_feature_list() {
        let manifest = "[features]\ndefault = [\"sqlite\", \"postgres\"]\n";
        assert_eq!(
            Manifest::new(manifest).default_features(),
            Ok(vec!["sqlite".to_owned(), "postgres".to_owned()]),
            "the declared default list"
        );
    }

    #[test]
    fn ignores_a_comment_that_mentions_the_expected_list() {
        assert_eq!(
            Manifest::new(COMMENTED).default_features(),
            Ok(vec![
                "sqlite".to_owned(),
                "postgres".to_owned(),
                "async".to_owned()
            ]),
            "the real list, not the comment"
        );
    }

    #[test]
    fn parses_a_multi_line_array() {
        let manifest = "[features]\ndefault = [\n    \"sqlite\",\n    \"postgres\",\n]\n";
        assert_eq!(
            Manifest::new(manifest).default_features(),
            Ok(vec!["sqlite".to_owned(), "postgres".to_owned()]),
            "the multi-line list"
        );
    }

    #[test]
    fn rejects_a_manifest_without_a_default_key() {
        let error = Manifest::new("[features]\nsqlite = []\n")
            .default_features()
            .expect_err("a missing default key must fail");
        assert!(
            error.contains("no default key"),
            "unexpected error: {error}"
        );
    }

    #[test]
    fn rejects_a_non_string_entry() {
        let error = Manifest::new("[features]\ndefault = [\"sqlite\", 7]\n")
            .default_features()
            .expect_err("a non-string entry must fail");
        assert!(
            error.contains("unexpected '7'"),
            "unexpected error: {error}"
        );
    }

    /// Renders a feature list with the given layout choices.
    fn render(features: &[String], sep: &str, lead: &str, trailing_comma: bool) -> String {
        let mut body = features
            .iter()
            .map(|feature| format!("\"{feature}\""))
            .collect::<Vec<_>>()
            .join(sep);
        // A trailing comma after an empty body would render `[,]`, which is
        // not valid TOML, so only a non-empty list may carry one.
        if trailing_comma && !features.is_empty() {
            body.push(',');
        }
        format!("[features]\ndefault = [{lead}{body}{lead}]\n")
    }

    proptest! {
        #![proptest_config(ProptestConfig::with_cases(64))]

        /// Any generated list survives rendering and parsing with arbitrary
        /// whitespace, separators, and optional trailing commas.
        #[test]
        fn round_trips_generated_lists(
            features in prop::collection::vec("[a-z_][a-z0-9_-]{0,12}", 0..8),
            sep in prop::sample::select(vec![",", ", ", ",\n    "]),
            lead in prop::sample::select(vec!["", " ", "\n    "]),
            trailing_comma in any::<bool>(),
        ) {
            // A duplicate would be a different list after parsing only if the
            // parser silently merged entries, so generate a set-like list.
            let mut unique = features;
            unique.sort();
            unique.dedup();
            let text = render(&unique, sep, lead, trailing_comma);
            prop_assert_eq!(
                Manifest::new(&text).default_features(),
                Ok(unique),
                "rendered: {:?}",
                text
            );
        }

        /// A trailing comment, including one that names the expected list,
        /// never changes the parsed value.
        #[test]
        fn comments_are_ignored(
            features in prop::collection::vec("[a-z_][a-z0-9_-]{0,12}", 0..6),
            comment in ".*",
        ) {
            let mut unique = features;
            unique.sort();
            unique.dedup();
            let base = render(&unique, ", ", "", false);
            let commented = base.replace(
                "default = [",
                &format!("default = [ # {comment}\n"),
            );
            prop_assert_eq!(
                Manifest::new(&commented).default_features(),
                Ok(unique),
                "rendered: {:?}",
                commented
            );
        }
    }
}
