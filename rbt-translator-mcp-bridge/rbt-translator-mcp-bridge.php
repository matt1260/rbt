<?php
/**
 * Plugin Name: RBT Translator MCP Bridge
 * Description: Registers rbt/ abilities (WordPress Abilities API) so an agent connected through the site's MCP server can find, translate, check and publish translations without calling a translation API. Wraps RBT Translator for pages and posts; calls the reader's private agent API (read.realbible.tech/api/agent/) for chapters, paraphrases and titles.
 * Version: 0.1.0
 * Author: Real Bible Translation Project
 * Requires at least: 6.9
 * Requires PHP: 7.4
 * Requires Plugins: rbt-translator
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

final class RBT_MCP_Bridge {

	const OPTION   = 'rbt_mcp_bridge';
	const CATEGORY = 'rbt-translation';
	const SCHOLARSHIP_CATEGORY = 'rbt-scholarship';
	const KINDS    = array( 'page', 'chapter', 'paraphrase', 'title' );
	// Segments of a long page translated a batch at a time, kept until the page is finalized.
	const STAGE_PREFIX = 'rbt_agent_stage_';
	const METHODOLOGY_PAGE = 10300;
	// A page translation being worked by an agent; RBT Translator's queue never touches it.
	const AGENT_STATUS = 'agent';
	const CLAIM_TTL    = 7200; // 2 hours, as on the reader; every save renews it
	const TRANSLATABLE_ATTRS = array( 'alt', 'title', 'aria-label', 'data-label' );

	public static function init() {
		add_action( 'wp_abilities_api_categories_init', array( __CLASS__, 'register_category' ) );
		add_action( 'wp_abilities_api_init', array( __CLASS__, 'register_abilities' ) );
	}

	// ── Registration ─────────────────────────────────────────────────────────

	public static function register_category() {
		if ( function_exists( 'wp_register_ability_category' ) ) {
			wp_register_ability_category( self::CATEGORY, array(
				'label'       => 'RBT translation',
				'description' => 'Translating the Real Bible Translation and its site into 70+ languages without a translation API.',
			) );
			wp_register_ability_category( self::SCHOLARSHIP_CATEGORY, array(
				'label'       => 'RBT scholarship (read-only)',
				'description' => 'Looking up the RBT text, the Hebrew and Greek beneath it, its glosses, footnotes and edit history. Nothing here changes anything.',
			) );
		}
	}

	private static function kind_prop( $kinds = null ) {
		return array(
			'type'        => 'string',
			'enum'        => $kinds ? $kinds : self::KINDS,
			'description' => 'page = a WordPress page or post; chapter = a reader chapter (verses, footnotes, book title); paraphrase = a translated Reader\'s Paraphrase; title = book titles left stale by an English rename.',
		);
	}

	private static function props( array $only ) {
		$all = array(
			'kind'       => self::kind_prop(),
			'language'   => array( 'type' => 'string', 'description' => 'Target language code, e.g. "es", "sr", "zh".' ),
			'source_id'  => array( 'type' => 'integer', 'description' => 'kind=page: the English WordPress post/page ID.' ),
			'book'       => array( 'type' => 'string', 'description' => 'kind=chapter/paraphrase: book name as the reader uses it, e.g. "John", "1 John", "Genesis".' ),
			'chapter'    => array( 'type' => 'integer', 'description' => 'kind=chapter/paraphrase: chapter number.' ),
			'job_id'     => array( 'type' => array( 'string', 'integer' ), 'description' => 'kind=chapter/paraphrase: the job returned by get-source-content.' ),
			'limit'      => array( 'type' => 'integer', 'minimum' => 1, 'maximum' => 500, 'description' => 'Maximum rows to return (default 50).' ),
			'segments'   => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=page: {"<marker>": "translated segment"}; marker "0" is the title. Every marker from get-source-content is required.' ),
			'verses'     => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=chapter: {"<verse number>": "translated verse HTML"}.' ),
			'footnotes'  => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=chapter: {"<footnote id>": "translated footnote HTML"}.' ),
			'titles'     => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=chapter/title: {"<key>": "translated title"} using the keys given.' ),
			'extras'     => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=chapter: other items, e.g. {"judas_commentary": "..."}.' ),
			'blocks'     => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=paraphrase: {"<n>": "translated block"} — all of them.' ),
			'notes'      => array( 'type' => 'object', 'additionalProperties' => array( 'type' => 'string' ), 'description' => 'kind=paraphrase: {"N<n>": "translated image note"} — all of them.' ),
			'publish'    => array( 'type' => 'boolean', 'default' => true, 'description' => 'false = save as a draft readers do not see; publish later with publish-translation.' ),
			'source_modified' => array( 'type' => 'string', 'description' => 'kind=page: the source_modified value from get-source-content, so a page edited in between is not overwritten with a translation of the old text.' ),
			'agent'      => array( 'type' => 'string', 'description' => 'Optional name of the agent, recorded with the work.' ),
			'claim_token' => array( 'type' => 'string', 'description' => 'The claim_token returned by get-source-content. Required to save or release; give it to get-source-content again to renew your claim and see what is left.' ),
			'request_key' => array( 'type' => 'string', 'description' => 'Optional idempotency key: repeating get-source-content with the same key returns the claim already made instead of taking another item (use it when a reply may have been lost).' ),
			'detail'     => array( 'type' => 'boolean', 'description' => 'Include per-book figures.' ),
			'after_segment' => array( 'type' => 'integer', 'minimum' => 0, 'description' => 'kind=page paging: return only segments after this segment ID (use next_after_segment from the previous reply). Saving in between does not shift the IDs.' ),
			'segment_limit' => array( 'type' => 'integer', 'minimum' => 1, 'maximum' => 500, 'description' => 'kind=page paging: at most this many segments.' ),
			'max_chars'  => array( 'type' => 'integer', 'minimum' => 500, 'description' => 'kind=page paging: stop adding segments once their English text reaches this many characters (at least one segment is always returned).' ),
			'segment_ids' => array( 'type' => array( 'string', 'array' ), 'items' => array( 'type' => 'integer' ), 'description' => 'kind=page: only these segment IDs, as a list or ranges like "1-40,42,50-60".' ),
			'include_staged' => array( 'type' => 'boolean', 'description' => 'kind=page: also return segments already staged with save-segments (to revise them). Default false.' ),
		);
		$out = array();
		foreach ( $only as $k ) {
			$out[ $k ] = $all[ $k ];
		}
		return $out;
	}

	private static function ability( $name, $label, $description, array $props, array $required, $callback, $readonly, $category = self::CATEGORY ) {
		wp_register_ability( 'rbt/' . $name, array(
			'label'               => $label,
			'description'         => $description,
			'category'            => $category,
			'input_schema'        => array(
				'type'                 => 'object',
				'properties'           => $props ? $props : (object) array(),
				'required'             => $required,
				'additionalProperties' => false,
			),
			'output_schema'       => array( 'type' => 'object', 'additionalProperties' => true ),
			'execute_callback'    => $callback,
			'permission_callback' => static function () {
				return current_user_can( 'manage_options' );
			},
			'meta'                => array(
				'show_in_rest' => true,
				'mcp'          => array( 'public' => true ),
				'annotations'  => array( 'readonly' => $readonly, 'destructive' => false, 'idempotent' => $readonly ),
			),
		) );
	}

	public static function register_abilities() {
		if ( ! function_exists( 'wp_register_ability' ) ) {
			return;
		}
		$c = __CLASS__;
		self::ability( 'list-languages', 'List translation languages',
			'Languages the site translates into: kind=page gives the WordPress page languages, other kinds the reader languages; without kind, both.',
			self::props( array( 'kind' ) ), array(), array( $c, 'list_languages' ), true );
		self::ability( 'get-untranslated', 'Find missing translations',
			'Work waiting for an agent: queued page translations, pending chapter jobs and paraphrase requests. With kind=page and source_id, the languages that page has no translation in.',
			self::props( array( 'kind', 'language', 'source_id', 'limit' ) ), array(), array( $c, 'get_untranslated' ), true );
		self::ability( 'get-outdated', 'Find outdated translations',
			'Translations made from an older version of the English than the one now published, so only what changed needs translating again: pages (by segment), chapter verses (New Testament fingerprints; needs language), paraphrases and titles.',
			self::props( array( 'kind', 'language', 'limit' ) ), array(), array( $c, 'get_outdated' ), true );
		self::ability( 'get-source-content', 'Get content to translate',
			'Claims one item and returns everything needed to translate it: only the parts that are missing or outdated, under the keys to translate them by, plus the full instructions (rules, glossary, language notes). Name the item (kind=page: source_id + language; chapter/paraphrase: book + chapter + language, or job_id; title: language) or omit it to be given the NEXT item waiting (optionally in one language) — any number of agents can do this at once and never receive the same item. Returns a claim_token, valid 2 hours and renewed by every save, which save-translation and release-translation require. LONG PAGES: page through the segments with segment_limit and/or max_chars (then after_segment=next_after_segment, with the same claim_token), save each batch with save-segments, and finish with finalize-translation. Segments already staged are left out, so a later session resumes where the last one stopped.',
			self::props( array( 'kind', 'source_id', 'book', 'chapter', 'language', 'job_id', 'agent', 'claim_token', 'request_key', 'after_segment', 'segment_limit', 'max_chars', 'segment_ids', 'include_staged' ) ), array( 'kind' ), array( $c, 'get_source_content' ), false );
		self::ability( 'save-segments', 'Save some segments of a page',
			'kind=page only. Checks and stages a batch of translated segments ({"<segment id>": "translation"}) of a page claimed with get-source-content, without needing the rest of the page. Each segment is checked on its own: good ones are kept even if others in the batch are rejected (the reply lists each rejected ID and why). Staged segments are not visible to readers, survive across sessions and claims, and are dropped automatically if their English paragraph is edited. Requires claim_token and source_modified. When remaining is 0, call finalize-translation.',
			self::props( array( 'source_id', 'language', 'segments', 'source_modified', 'claim_token', 'agent' ) ), array( 'source_id', 'language', 'segments', 'claim_token', 'source_modified' ), array( $c, 'save_segments' ), false );
		self::ability( 'get-page-progress', 'Page translation progress',
			'kind=page. For one English page (source_id), per language: segments done (from an earlier translation), staged (saved with save-segments, not yet published), remaining, and the IDs of each as ranges ("1-40,42"); whether someone holds a claim on it; and its state (complete, in_progress, not_started, outdated, untracked). With language, just that one. Read-only; claims nothing.',
			self::props( array( 'source_id', 'language' ) ), array( 'source_id' ), array( $c, 'get_page_progress' ), true );
		self::ability( 'finalize-translation', 'Finish a page translation',
			'kind=page only. When every segment is staged (or reused from the previous translation), checks each again, assembles the page, stores it and publishes it (publish=false: draft) and clears the staging. If anything is still missing or fails a check, nothing is stored and the reply lists the remaining or failing segment IDs. Requires claim_token.',
			self::props( array( 'source_id', 'language', 'source_modified', 'claim_token', 'publish', 'agent' ) ), array( 'source_id', 'language', 'claim_token' ), array( $c, 'finalize_translation' ), false );
		self::ability( 'validate-translation', 'Check a translation',
			'Runs every check save-translation runs (all keys present, HTML tags and attributes unchanged, Hebrew/Greek untouched, no placeholders) without saving. Same input as save-translation.',
			self::props( array( 'kind', 'source_id', 'language', 'job_id', 'segments', 'verses', 'footnotes', 'titles', 'extras', 'blocks', 'notes', 'source_modified' ) ), array( 'kind' ), array( $c, 'validate_translation' ), true );
		self::ability( 'save-translation', 'Save a translation',
			'Checks and stores translated content for one item fetched with get-source-content. All-or-nothing: if any part fails a check, nothing is stored and every problem is listed. Published immediately unless publish=false.',
			self::props( array( 'kind', 'source_id', 'language', 'job_id', 'segments', 'verses', 'footnotes', 'titles', 'extras', 'blocks', 'notes', 'source_modified', 'publish', 'agent', 'claim_token' ) ), array( 'kind', 'claim_token' ), array( $c, 'save_translation' ), false );
		self::ability( 'save-batch', 'Save several translations',
			'Runs save-translation for each item in "items" (each item takes the same fields as save-translation). Items are independent: one failing does not stop the others.',
			array( 'items' => array( 'type' => 'array', 'minItems' => 1, 'maxItems' => 100, 'items' => array( 'type' => 'object' ) ) ),
			array( 'items' ), array( $c, 'save_batch' ), false );
		self::ability( 'publish-translation', 'Publish a translation',
			'Makes a translation saved with publish=false visible to readers. kind=page: source_id + language; kind=chapter: book, chapter, language; kind=paraphrase: job_id; kind=title: language (optional).',
			self::props( array( 'kind', 'source_id', 'language', 'book', 'chapter', 'job_id' ) ), array( 'kind' ), array( $c, 'publish_translation' ), false );
		self::ability( 'release-translation', 'Release a claimed item',
			'Gives back an item claimed with get-source-content without saving anything more, so another agent can take it. kind=page: segments staged with save-segments are kept for whoever continues, unless discard_staged=true.',
			array_merge( self::props( array( 'kind', 'source_id', 'language', 'job_id', 'claim_token' ) ), array( 'reason' => array( 'type' => 'string' ), 'failed' => array( 'type' => 'boolean' ), 'discard_staged' => array( 'type' => 'boolean' ) ) ),
			array( 'kind', 'claim_token' ), array( $c, 'release_translation' ), false );
		self::ability( 'get-translation', 'Read a translation',
			'An existing translation as readers see it (and any drafts): kind=page by source_id + language; kind=chapter/paraphrase by book, chapter, language; kind=title by language.',
			self::props( array( 'kind', 'source_id', 'language', 'book', 'chapter' ) ), array( 'kind', 'language' ), array( $c, 'get_translation' ), true );
		self::ability( 'get-glossary', 'Get the glossary and rules',
			'The translation terminology (sense, what to use, what to avoid; with language: the required rendering and candidate renderings) and the rule lists every translation follows. Read this before translating.',
			self::props( array( 'language' ) ), array(), array( $c, 'get_glossary' ), true );
		self::ability( 'update-glossary', 'Update the glossary and rules',
			'Adds or changes glossary terms and per-language renderings ({"<lang>": "rendering"} or {"<lang>": {"rendering": "...", "status": "candidate"}}; candidates are stored but not used until approved), removes terms, and optionally replaces a rule list (chapter, footnote or both).',
			array(
				'terms'  => array( 'type' => 'array', 'items' => array( 'type' => 'object' ) ),
				'remove' => array( 'type' => 'array', 'items' => array( 'type' => 'string' ) ),
				'rules'  => array( 'type' => 'object' ),
			), array(), array( $c, 'update_glossary' ), false );
		self::ability( 'get-progress', 'Translation progress',
			'Translation completeness: the queues, page translations per language, the reader\'s New Testament coverage and paraphrase coverage. With book (and optionally language): how much of that book is synchronized with the English master, outdated, or still to translate, per language.',
			array_merge( self::props( array( 'kind', 'language', 'detail' ) ), array( 'book' => array( 'type' => 'string' ) ) ),
			array(), array( $c, 'get_progress' ), true );
		self::register_scholarship();
	}

	/** Phase 2: read-only lookups, forwarded to the reader. Independent of the translation queue. */
	private static function register_scholarship() {
		$c    = __CLASS__;
		$s    = self::SCHOLARSHIP_CATEGORY;
		$book = array( 'type' => 'string', 'description' => 'Book name or abbreviation as the reader knows it: "Genesis", "1 John", "Joel", "Joseph and Aseneth".' );
		$ch   = array( 'type' => 'integer', 'minimum' => 1, 'description' => 'Chapter number (the reader\'s numbering).' );
		$vs   = array( 'type' => 'integer', 'minimum' => 1, 'description' => 'Verse number (the reader\'s numbering).' );
		$lim  = array( 'type' => 'integer', 'minimum' => 1, 'maximum' => 200, 'description' => 'Page size (default 50).' );
		$off  = array( 'type' => 'integer', 'minimum' => 0, 'description' => 'Rows to skip, for the next page.' );
		$str  = array( 'type' => 'string', 'description' => 'Strong\'s number with its language letter: "H216", "G611".' );
		$find = function ( $lang ) {
			return array(
				'query' => array( 'type' => 'string', 'description' => "The {$lang} form (accents/vowel points optional), English gloss, Strong's number or parsing code to look for, according to field." ),
				'field' => array( 'type' => 'string', 'enum' => array( 'form', 'gloss', 'strongs', 'morph' ), 'default' => 'form', 'description' => 'What query is matched against: the word itself, its RBT gloss, its Strong\'s number, or its parsing.' ),
			);
		};
		$consult = ' Translators: consult this to understand unusual RBT English; translate the RBT English, never the original or a traditional reading.';

		self::ability( 'get-verse', 'Get a verse with its Hebrew/Greek',
			'One verse: the RBT literal and paraphrase, the Hebrew or Greek, every word with its RBT gloss, Strong\'s number and parsing, the footnote IDs, and parallel translations (Julia Smith 1876, LITV, Brenton Septuagint). Old Testament references use the reader\'s numbering; hebrew_numbering appears where the Hebrew differs (e.g. Joel 2:28 = Joel 3:1).' . $consult,
			array( 'book' => $book, 'chapter' => $ch, 'verse' => $vs, 'parallels' => array( 'type' => 'boolean', 'default' => true ), 'interlinear' => array( 'type' => 'boolean', 'default' => true ) ),
			array( 'book', 'chapter', 'verse' ), array( $c, 'scholarship_get_verse' ), true, $s );
		self::ability( 'get-chapter', 'Get a chapter',
			'A whole chapter, verse by verse: the RBT literal, the paraphrase where it differs, and the Hebrew or Greek. format=html keeps the reader\'s markup (colours, footnote anchors).',
			array( 'book' => $book, 'chapter' => $ch, 'format' => array( 'type' => 'string', 'enum' => array( 'text', 'html' ), 'default' => 'text' ), 'original' => array( 'type' => 'boolean', 'default' => true, 'description' => 'Include the Hebrew/Greek.' ) ),
			array( 'book', 'chapter' ), array( $c, 'scholarship_get_chapter' ), true, $s );
		self::ability( 'search-hebrew', 'Search the Hebrew',
			'Old Testament words by Hebrew form, RBT gloss, Strong\'s number or parsing, each with its reference, gloss and parsing. Optionally within one book. Paged with limit/offset.',
			array_merge( $find( 'Hebrew' ), array( 'book' => $book, 'limit' => $lim, 'offset' => $off ) ),
			array( 'query' ), array( $c, 'scholarship_search_hebrew' ), true, $s );
		self::ability( 'search-greek', 'Search the Greek',
			'New Testament words by Greek form, RBT gloss, Strong\'s number or parsing, each with its reference, gloss and parsing. Optionally within one book. Paged with limit/offset.',
			array_merge( $find( 'Greek' ), array( 'book' => $book, 'limit' => $lim, 'offset' => $off ) ),
			array( 'query' ), array( $c, 'scholarship_search_greek' ), true, $s );
		self::ability( 'get-lexeme', 'Look up a word (lexicon)',
			'A Strong\'s number\'s lexicon entry. Hebrew: Strong\'s, BDB, Fürst and Gesenius; Greek: lemma, forms and the RBT\'s glosses, with a Logeion link.' . $consult,
			array( 'strongs' => $str ), array( 'strongs' ), array( $c, 'scholarship_get_lexeme' ), true, $s );
		self::ability( 'get-occurrences', 'Every occurrence of a word',
			'Every verse a Strong\'s number occurs in, with the RBT gloss at each and how often each gloss is used: how the RBT renders the word consistently.' . $consult,
			array( 'strongs' => $str, 'limit' => $lim, 'offset' => $off ), array( 'strongs' ), array( $c, 'scholarship_get_occurrences' ), true, $s );
		self::ability( 'get-footnotes', 'Get footnotes',
			'The RBT footnotes of a verse, or of a whole chapter when verse is omitted, as text and HTML with their IDs.',
			array( 'book' => $book, 'chapter' => $ch, 'verse' => $vs ), array( 'book', 'chapter' ), array( $c, 'scholarship_get_footnotes' ), true, $s );
		self::ability( 'get-revisions', 'Edit history',
			'The reader\'s edit log, newest first: each entry is the text AFTER that edit (earlier text is not kept, so a revision can be read but not undone from here). Filter by book/chapter/verse, version and date.',
			array(
				'book' => $book, 'chapter' => $ch, 'verse' => $vs,
				'version' => array( 'type' => 'string', 'description' => 'e.g. "New Testament", "Paraphrase", "Hebrew Literal", "New Testament Footnote", "Hebrew Footnote".' ),
				'since' => array( 'type' => 'string', 'description' => 'Only edits on or after this date (YYYY-MM-DD).' ),
				'limit' => $lim, 'offset' => $off,
			),
			array(), array( $c, 'scholarship_get_revisions' ), true, $s );
		self::ability( 'get-translation-rules', 'Translation rules and method',
			'Everything a translator of the RBT must follow: the rule lists, the glossary (with a language: its required renderings) and, by default, the text of the site\'s Methodology page explaining why the RBT translates as it does.',
			array( 'language' => array( 'type' => 'string', 'description' => 'Optional target language code.' ), 'include_methodology' => array( 'type' => 'boolean', 'default' => true ) ),
			array(), array( $c, 'scholarship_get_translation_rules' ), true, $s );
	}

	// ── Plumbing ─────────────────────────────────────────────────────────────

	private static function translator() {
		if ( ! class_exists( 'RBT_Translator' ) ) {
			return new WP_Error( 'rbt_no_translator', 'RBT Translator is not active.' );
		}
		return RBT_Translator::instance();
	}

	/** Calls a private RBT_Translator method (the bridge wraps it rather than changing it). */
	private static function t( $method, ...$args ) {
		$t = self::translator();
		if ( is_wp_error( $t ) ) {
			throw new RuntimeException( $t->get_error_message() );
		}
		$m = new ReflectionMethod( $t, $method );
		$m->setAccessible( true );
		return $m->invoke( $t, ...$args );
	}

	private static function reader( $ability, array $input ) {
		$opt   = get_option( self::OPTION, array() );
		$url   = ! empty( $opt['reader_url'] ) ? $opt['reader_url'] : 'https://read.realbible.tech/api/agent/';
		$token = isset( $opt['reader_token'] ) ? $opt['reader_token'] : '';
		if ( ! $token ) {
			return new WP_Error( 'rbt_reader_not_configured', 'The reader agent API token is not configured (option rbt_mcp_bridge.reader_token).' );
		}
		$resp = wp_remote_post( $url, array(
			'timeout' => 90,
			'headers' => array( 'Authorization' => 'Bearer ' . $token, 'Content-Type' => 'application/json' ),
			'body'    => wp_json_encode( array( 'ability' => $ability, 'input' => (object) $input ) ),
		) );
		if ( is_wp_error( $resp ) ) {
			return new WP_Error( 'rbt_reader_unreachable', 'The reader did not answer: ' . $resp->get_error_message() );
		}
		$data = json_decode( wp_remote_retrieve_body( $resp ), true );
		if ( ! is_array( $data ) ) {
			return new WP_Error( 'rbt_reader_bad_reply', 'The reader replied with HTTP ' . wp_remote_retrieve_response_code( $resp ) . ' and no JSON.' );
		}
		if ( empty( $data['ok'] ) ) {
			$code = ! empty( $data['conflict'] ) ? 'rbt_claim_conflict' : 'rbt_reader_error';
			return new WP_Error( $code, isset( $data['error'] ) ? $data['error'] : 'Reader error', array( 'status' => wp_remote_retrieve_response_code( $resp ) ) );
		}
		return $data['result'];
	}

	private static function input( $input ) {
		return is_array( $input ) ? $input : array();
	}

	private static function kind( array $in ) {
		return isset( $in['kind'] ) ? $in['kind'] : null;
	}

	/** Forward a reader-side call, dropping the WordPress-only fields. */
	private static function forward( $ability, array $in ) {
		unset( $in['source_id'], $in['segments'], $in['source_modified'] );
		return self::reader( $ability, $in );
	}

	private static function wrap( callable $fn ) {
		try {
			return $fn();
		} catch ( Throwable $e ) {
			if ( $e->getCode() === 409 ) {
				return new WP_Error( 'rbt_claim_conflict', $e->getMessage(), array( 'status' => 409, 'retryable' => true ) );
			}
			return new WP_Error( 'rbt_bridge_error', $e->getMessage() );
		}
	}

	// ── Pages: claims (many agents at once) ───────────────────────────────────
	// A claim is the row's status flipped to 'agent' by a conditional UPDATE (only one agent
	// can win it) plus a transient holding the claim token, the agent and the status to restore
	// on release. Saving and releasing need the token.

	private static function now_mysql() {
		return current_time( 'mysql' );
	}

	private static function stale_mysql() {
		return gmdate( 'Y-m-d H:i:s', current_time( 'timestamp' ) - self::CLAIM_TTL );
	}

	private static function claim_key( $row_id ) {
		return 'rbt_agent_claim_' . intval( $row_id );
	}

	private static function conflict( $message ) {
		return new RuntimeException( $message, 409 );
	}

	/** Claim one row (by id). Returns the token; throws a 409 RuntimeException if someone else holds it. */
	private static function claim_row( $row, $agent, $token = null ) {
		global $wpdb;
		$held = get_transient( self::claim_key( $row->id ) );
		$won  = $wpdb->query( $wpdb->prepare(
			'UPDATE ' . self::table() . " SET status=%s, updated_at=%s WHERE id=%d AND (status <> %s OR updated_at < %s)",
			self::AGENT_STATUS, self::now_mysql(), $row->id, self::AGENT_STATUS, self::stale_mysql()
		) );
		if ( ! $won ) {
			if ( $token && is_array( $held ) && hash_equals( $held['token'], $token ) ) {
				$wpdb->update( self::table(), array( 'updated_at' => self::now_mysql() ), array( 'id' => $row->id ) );
				set_transient( self::claim_key( $row->id ), $held, self::CLAIM_TTL );
				return $token; // renewing your own claim
			}
			throw self::conflict( sprintf( 'Page %d (%s) is being translated by %s.', $row->source_post_id, $row->lang, is_array( $held ) ? $held['agent'] : 'another agent' ) );
		}
		$prev = $row->status === self::AGENT_STATUS ? ( is_array( $held ) ? $held['prev'] : 'queued' ) : $row->status;
		$tok  = wp_generate_password( 24, false );
		set_transient( self::claim_key( $row->id ), array( 'token' => $tok, 'agent' => $agent, 'prev' => $prev ), self::CLAIM_TTL );
		return $tok;
	}

	/** The row, if `token` still holds it; throws a 409 RuntimeException otherwise. */
	private static function held_row( $source_id, $lang, $token ) {
		$row  = self::row( $source_id, $lang );
		$held = $row ? get_transient( self::claim_key( $row->id ) ) : false;
		if ( ! $row || $row->status !== self::AGENT_STATUS || ! $token || ! is_array( $held ) || ! hash_equals( $held['token'], (string) $token ) ) {
			throw self::conflict( 'You no longer hold this page translation; call get-source-content again.' );
		}
		return array( $row, $held );
	}

	// ── Pages: checking ──────────────────────────────────────────────────────

	/** Tags (name + non-text attributes), shortcodes and protected tokens, in order. */
	private static function structure( $html ) {
		$out = array();
		preg_match_all( '#<(/?)([a-zA-Z][a-zA-Z0-9:-]*)\b((?:[^>"\']|"[^"]*"|\'[^\']*\')*)>|\[/?[a-zA-Z_][^\]]*\]|RBTPROTECTED\d+ENDPROTECTED#', (string) $html, $m, PREG_SET_ORDER );
		foreach ( $m as $t ) {
			if ( ! isset( $t[2] ) || $t[2] === '' ) { // shortcode or protected token: exact
				$out[] = $t[0];
				continue;
			}
			if ( $t[1] === '/' ) {
				$out[] = '</' . strtolower( $t[2] ) . '>';
				continue;
			}
			preg_match_all( '#([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?#', $t[3], $a, PREG_SET_ORDER );
			$attrs = array();
			foreach ( $a as $x ) {
				$k = strtolower( $x[1] );
				if ( in_array( $k, self::TRANSLATABLE_ATTRS, true ) ) {
					continue;
				}
				$v = isset( $x[4] ) && $x[4] !== '' ? $x[4] : ( isset( $x[3] ) && $x[3] !== '' ? $x[3] : ( isset( $x[2] ) ? $x[2] : '' ) );
				$attrs[] = $k . '="' . $v . '"';
			}
			sort( $attrs );
			$out[] = '<' . strtolower( $t[2] ) . ( $attrs ? ' ' . implode( ' ', $attrs ) : '' ) . '>';
		}
		return $out;
	}

	private static function protected_text( $html ) {
		preg_match_all( '#<span\b[^>]*class="[^"]*\b(?:heb|greek)\b[^"]*"[^>]*>(.*?)</span>#su', (string) $html, $m );
		return $m[1];
	}

	private static function check_segment( $source, $translated ) {
		if ( ! is_string( $translated ) || trim( $translated ) === '' ) {
			return array( 'empty translation' );
		}
		$problems = array();
		if ( preg_match( '/\[\[\s*RBTSEG|```|\[Translation (?:unavailable|error)/', $translated ) ) {
			$problems[] = 'contains a marker, code fence or placeholder';
		}
		$a = self::structure( $source );
		$b = self::structure( $translated );
		if ( $a !== $b ) {
			$n = min( count( $a ), count( $b ) );
			for ( $i = 0; $i < $n; $i++ ) {
				if ( $a[ $i ] !== $b[ $i ] ) {
					$problems[] = sprintf( 'markup differs at tag #%d: expected %s, got %s', $i + 1, $a[ $i ], $b[ $i ] );
					break;
				}
			}
			if ( $i === $n ) {
				$problems[] = sprintf( 'markup tag count differs: expected %d, got %d', count( $a ), count( $b ) );
			}
		}
		if ( self::protected_text( $source ) !== self::protected_text( $translated ) ) {
			$problems[] = 'Hebrew/Greek in a heb/greek span was changed (copy it exactly)';
		}
		return $problems;
	}

	// ── Pages: rows and plans ────────────────────────────────────────────────

	private static function table() {
		global $wpdb;
		return $wpdb->prefix . 'rbt_translations';
	}

	private static function row( $source_id, $lang ) {
		global $wpdb;
		return $wpdb->get_row( $wpdb->prepare( 'SELECT * FROM ' . self::table() . ' WHERE source_post_id=%d AND lang=%s', $source_id, $lang ) );
	}

	private static function page_source( array $in ) {
		$id   = isset( $in['source_id'] ) ? intval( $in['source_id'] ) : 0;
		$lang = isset( $in['language'] ) ? (string) $in['language'] : '';
		$src  = $id ? get_post( $id ) : null;
		if ( ! $src || ! in_array( $src->post_type, array( 'post', 'page' ), true ) ) {
			throw new InvalidArgumentException( 'source_id must be an English post or page.' );
		}
		if ( get_post_meta( $id, 'rbt_source_id', true ) ) {
			throw new InvalidArgumentException( 'That post is itself a translation; give the English source_id.' );
		}
		$langs = self::t( 'languages' );
		if ( ! $lang || $lang === 'en' || ! isset( $langs[ $lang ] ) ) {
			throw new InvalidArgumentException( 'language must be one of: ' . implode( ', ', array_diff( array_keys( $langs ), array( 'en' ) ) ) );
		}
		return array( $src, $lang, $langs[ $lang ] );
	}

	/**
	 * The English page's version as given out with its segments: post_modified plus a content
	 * hash (post_modified alone has one-second resolution, so an edit right after a fetch could
	 * slip through and a stale batch be staged against the new paragraph).
	 */
	private static function source_version( $src ) {
		return $src->post_modified . '#' . substr( md5( $src->post_title . "\0" . $src->post_content ), 0, 12 );
	}

	/** Whether a source_modified value an agent sends back still describes the page (old plain form accepted). */
	private static function source_matches( $src, $given ) {
		$given = (string) $given;
		return strpos( $given, '#' ) !== false ? hash_equals( self::source_version( $src ), $given ) : $given === $src->post_modified;
	}

	private static function plan( $src, $row ) {
		return self::t( 'plan_segment_translation', $src, (object) array( 'translated_post_id' => $row && $row->translated_post_id ? intval( $row->translated_post_id ) : 0 ) );
	}

	private static function page_instructions( $lang, $name ) {
		$rtl = in_array( $lang, array( 'he', 'ar', 'fa', 'ur' ), true );
		return array(
			'general'  => "Translate these consecutive segments of one web page into {$name} ({$lang}). This is the Real Bible Translation's site: keep the RBT's own deliberate, non-traditional wording and terms; never substitute the familiar wording of a Bible you know.",
			'segments' => implode( "\n", array(
				'- Keep every HTML tag and attribute exactly (only text between tags, and alt/title/data-label attribute values, are translated).',
				'- Keep shortcodes like [caption ...] exactly; translate only the human-readable text between them.',
				'- Copy RBTPROTECTED0ENDPROTECTED-style tokens verbatim.',
				'- Never change Hebrew or Greek inside <span class="heb"> / <span class="greek">.',
				'- Marker "0" is the page title.',
				'- Translate each segment in the context of the whole page.',
				$rtl ? '- The site adds the right-to-left wrapper itself; just translate.' : '',
			) ),
			'glossary' => 'Call rbt/get-glossary with this language for the required renderings of RBT terms.',
			'scholarship' => 'Where the English is unusual or ambiguous, rbt/get-verse, rbt/get-lexeme and rbt/get-occurrences show the Hebrew/Greek beneath it and how the RBT renders a word elsewhere. Use them to understand the English; translate the English, never the original or a traditional reading.',
		);
	}

	/** Problems with one translated segment (marker 0 is the title, which must be plain text). */
	private static function check_item( array $item, $text ) {
		if ( intval( $item['marker'] ) === 0 ) {
			return ( ! is_string( $text ) || trim( $text ) === '' || strpos( $text, '<' ) !== false ) ? array( 'the title must be plain text' ) : array();
		}
		return self::check_segment( $item['text'], $text );
	}

	/**
	 * The segments a save would store. Each todo segment comes from `segments` if given there,
	 * otherwise from staging (save-segments). Returns $missing (markers neither supplies) apart
	 * from $errors (segments that fail a check).
	 */
	private static function plan_page_save( array $in ) {
		list( $src, $lang ) = self::page_source( $in );
		if ( ! empty( $in['source_modified'] ) && ! self::source_matches( $src, $in['source_modified'] ) ) {
			throw new InvalidArgumentException( 'The English page was edited after get-source-content (' . $src->post_modified . '); fetch it again.' );
		}
		$row      = self::row( $src->ID, $lang );
		$plan     = self::plan( $src, $row );
		list( $stage ) = self::stage_prune( self::stage_load( $src->ID, $lang ), $plan );
		$segments = isset( $in['segments'] ) && is_array( $in['segments'] ) ? $in['segments'] : array();
		$errors   = array();
		$missing  = array();
		$received = array();
		$wanted   = array();
		$staged   = 0;
		foreach ( $plan['todo'] as $item ) {
			$wanted[ (string) intval( $item['marker'] ) ] = $item;
		}
		foreach ( $wanted as $k => $item ) {
			$k = (string) $k;
			if ( array_key_exists( $k, $segments ) ) {
				$text  = $segments[ $k ];
				$label = "segment {$k}";
			} elseif ( isset( $stage['entries'][ $item['key'] ] ) ) {
				$text  = $stage['entries'][ $item['key'] ]['text'];
				$label = "segment {$k} (staged)";
				$staged++;
			} else {
				$missing[] = intval( $k );
				continue;
			}
			foreach ( self::check_item( $item, $text ) as $p ) {
				$errors[] = "{$label}: {$p}";
			}
			$received[ intval( $k ) ] = trim( (string) $text );
		}
		foreach ( array_keys( $segments ) as $k ) {
			if ( ! isset( $wanted[ (string) $k ] ) ) {
				$errors[] = "segment {$k}: not awaiting translation";
			}
		}
		return array( $src, $lang, $row, $plan, $received, $errors, $missing, $staged );
	}

	// ── Pages: staged segments (long pages translated a batch at a time) ──────
	// Kept per (page, language) in a non-autoloaded option, keyed like RBT Translator's segment
	// map: md5 of the English segment ("t:" + md5 for the title). Editing an English paragraph gives
	// it a new key, so its staged translation stops matching and is dropped as invalidated; staged
	// segments of unchanged paragraphs survive edits elsewhere on the page. Nothing staged is
	// visible to readers until finalize-translation assembles and stores the page.

	private static function stage_option( $source_id, $lang ) {
		return self::STAGE_PREFIX . intval( $source_id ) . '_' . preg_replace( '/[^A-Za-z0-9_-]/', '', (string) $lang );
	}

	private static function stage_load( $source_id, $lang ) {
		$name = self::stage_option( $source_id, $lang );
		wp_cache_delete( $name, 'options' );
		$stage = get_option( $name, array() );
		return ( is_array( $stage ) ? $stage : array() ) + array( 'entries' => array() );
	}

	private static function stage_store( $source_id, $lang, array $stage ) {
		$name = self::stage_option( $source_id, $lang );
		if ( empty( $stage['entries'] ) ) {
			delete_option( $name );
			return;
		}
		$stage['updated'] = gmdate( 'c' );
		update_option( $name, $stage, false );
	}

	/** Drops staged segments that no longer match the English (or are already in the translation). */
	private static function stage_prune( array $stage, array $plan ) {
		$todo = array();
		foreach ( $plan['todo'] as $item ) {
			$todo[ $item['key'] ] = true;
		}
		$invalidated = 0;
		foreach ( array_keys( $stage['entries'] ) as $key ) {
			if ( ! isset( $todo[ $key ] ) ) {
				if ( ! isset( $plan['map'][ $key ] ) ) {
					$invalidated++;
				}
				unset( $stage['entries'][ $key ] );
			}
		}
		return array( $stage, $invalidated );
	}

	/** Serialises writers of one page translation's staging (MySQL named lock, released at the end). */
	private static function with_page_lock( $source_id, $lang, callable $fn ) {
		global $wpdb;
		$name = 'rbt_stage_' . intval( $source_id ) . '_' . $lang;
		if ( ! $wpdb->get_var( $wpdb->prepare( 'SELECT GET_LOCK(%s, 20)', $name ) ) ) {
			throw self::conflict( 'Another save of this page translation is still running; try again in a moment.' );
		}
		try {
			return $fn();
		} finally {
			$wpdb->query( $wpdb->prepare( 'SELECT RELEASE_LOCK(%s)', $name ) );
		}
	}

	/** Segment IDs that hold text: 0 (title) and 1-based positions of text segments. */
	private static function text_markers( $src, array $plan ) {
		static $cache = array();
		$key = $src->ID . '|' . self::source_version( $src );
		if ( ! isset( $cache[ $key ] ) ) {
			$ids = array( 0 );
			foreach ( $plan['segments'] as $i => $segment ) {
				if ( self::has_text( $segment ) ) {
					$ids[] = $i + 1;
				}
			}
			$cache[ $key ] = $ids;
		}
		return $cache[ $key ];
	}

	/** What is done (reused from the last translation), staged and remaining for one page translation. */
	private static function page_state( $src, $row, array $stage ) {
		$plan = self::plan( $src, $row );
		list( $stage, $invalidated ) = self::stage_prune( $stage, $plan );
		$staged    = array();
		$remaining = array();
		foreach ( $plan['todo'] as $item ) {
			if ( isset( $stage['entries'][ $item['key'] ] ) ) {
				$staged[] = intval( $item['marker'] );
			} else {
				$remaining[] = intval( $item['marker'] );
			}
		}
		$all  = self::text_markers( $src, $plan );
		$done = array_values( array_diff( $all, $staged, $remaining ) );
		return compact( 'plan', 'stage', 'invalidated', 'staged', 'remaining', 'done', 'all' );
	}

	/** [1,2,3,5,7,8] -> "1-3,5,7-8" */
	private static function ranges( array $ids ) {
		$ids = array_values( array_unique( array_map( 'intval', $ids ) ) );
		sort( $ids );
		$out   = array();
		$count = count( $ids );
		for ( $i = 0; $i < $count; $i++ ) {
			$start = $ids[ $i ];
			while ( $i + 1 < $count && $ids[ $i + 1 ] === $ids[ $i ] + 1 ) {
				$i++;
			}
			$out[] = $start === $ids[ $i ] ? (string) $start : $start . '-' . $ids[ $i ];
		}
		return implode( ',', $out );
	}

	/** "1-3,5" or [1,2,3,5] -> [1,2,3,5] */
	private static function parse_ids( $spec ) {
		if ( is_array( $spec ) ) {
			return array_map( 'intval', $spec );
		}
		$ids = array();
		foreach ( preg_split( '/\s*,\s*/', trim( (string) $spec ), -1, PREG_SPLIT_NO_EMPTY ) as $part ) {
			if ( preg_match( '/^(\d+)\s*-\s*(\d+)$/', $part, $m ) ) {
				$ids = array_merge( $ids, range( intval( $m[1] ), max( intval( $m[1] ), min( intval( $m[2] ), intval( $m[1] ) + 5000 ) ) ) );
			} elseif ( ctype_digit( $part ) ) {
				$ids[] = intval( $part );
			} else {
				throw new InvalidArgumentException( 'segment_ids: cannot read "' . $part . '"; use IDs and ranges like "1-40,42".' );
			}
		}
		return $ids;
	}

	private static function renew_claim( $row, array $held ) {
		global $wpdb;
		$wpdb->update( self::table(), array( 'updated_at' => self::now_mysql() ), array( 'id' => $row->id ) );
		set_transient( self::claim_key( $row->id ), $held, self::CLAIM_TTL );
	}

	private static function plain( $html, $max ) {
		$text = html_entity_decode( wp_strip_all_tags( preg_replace( '/\[\/?[a-zA-Z_][^\]]*\]/', ' ', (string) $html ) ), ENT_QUOTES, 'UTF-8' );
		$text = trim( preg_replace( '/\s+/u', ' ', $text ) );
		return mb_strlen( $text ) > $max ? mb_substr( $text, 0, $max ) . '…' : $text;
	}

	// ── Abilities ────────────────────────────────────────────────────────────

	public static function list_languages( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in    = self::input( $input );
			$kind  = self::kind( $in );
			$out   = array();
			if ( ! $kind || $kind === 'page' ) {
				$out['page'] = array();
				foreach ( self::t( 'languages' ) as $code => $name ) {
					if ( $code !== 'en' ) {
						$out['page'][] = array( 'code' => $code, 'name' => $name );
					}
				}
			}
			if ( $kind !== 'page' ) {
				$r = self::reader( 'list-languages', array() );
				if ( is_wp_error( $r ) ) {
					$out['reader_error'] = $r->get_error_message();
				} else {
					$out['reader'] = $r['languages'];
				}
			}
			return $out;
		} );
	}

	public static function get_untranslated( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in    = self::input( $input );
			$kind  = self::kind( $in );
			$limit = max( 1, min( 500, intval( isset( $in['limit'] ) ? $in['limit'] : 50 ) ) );
			$out   = array();
			if ( ! $kind || $kind === 'page' ) {
				if ( ! empty( $in['source_id'] ) ) {
					$src = get_post( intval( $in['source_id'] ) );
					if ( ! $src ) {
						throw new InvalidArgumentException( 'No such source_id.' );
					}
					$have = $wpdb->get_col( $wpdb->prepare( 'SELECT lang FROM ' . self::table() . " WHERE source_post_id=%d AND status='completed'", $src->ID ) );
					$missing = array_values( array_diff( array_keys( self::t( 'languages' ) ), array_merge( array( 'en' ), $have ) ) );
					$out['page'] = array( 'source_id' => $src->ID, 'title' => $src->post_title, 'missing_languages' => $missing );
				} else {
					$stale = self::stale_mysql();
					$sql   = 'SELECT t.source_post_id, t.lang, t.status, t.updated_at, p.post_title FROM ' . self::table() . " t JOIN {$wpdb->posts} p ON p.ID=t.source_post_id WHERE (t.status IN ('queued','failed') OR (t.status=%s AND t.updated_at < %s))";
					$args  = array( self::AGENT_STATUS, $stale );
					if ( ! empty( $in['language'] ) ) {
						$sql   .= ' AND t.lang=%s';
						$args[] = $in['language'];
					}
					$sql   .= ' ORDER BY t.created_at LIMIT %d';
					$args[] = $limit;
					$out['page'] = $wpdb->get_results( $wpdb->prepare( $sql, $args ), ARRAY_A );
				}
			}
			if ( $kind !== 'page' ) {
				$r = self::forward( 'get-untranslated', $in );
				if ( is_wp_error( $r ) ) {
					$out['reader_error'] = $r->get_error_message();
				} else {
					$out = array_merge( $out, $r );
				}
			}
			return $out;
		} );
	}

	public static function get_outdated( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in    = self::input( $input );
			$kind  = self::kind( $in );
			$limit = max( 1, min( 500, intval( isset( $in['limit'] ) ? $in['limit'] : 50 ) ) );
			$out   = array();
			if ( ! $kind || $kind === 'page' ) {
				$sql  = 'SELECT t.source_post_id, t.lang, t.translated_post_id, t.last_translated FROM ' . self::table() . " t JOIN {$wpdb->posts} p ON p.ID=t.source_post_id WHERE t.status='completed' AND t.translated_post_id > 0 AND p.post_modified > t.last_translated";
				$args = array();
				if ( ! empty( $in['language'] ) ) {
					$sql   .= ' AND t.lang=%s';
					$args[] = $in['language'];
				}
				$rows = $args ? $wpdb->get_results( $wpdb->prepare( $sql, $args ) ) : $wpdb->get_results( $sql );
				$list = array();
				foreach ( $rows as $r ) {
					$src  = get_post( $r->source_post_id );
					$plan = self::plan( $src, $r );
					if ( ! empty( $plan['todo'] ) ) {
						// No stored segments: translated before RBT Translator kept segment maps, so what
						// changed cannot be known — redoing it means translating the whole page.
						$mapped = ! empty( $plan['map'] );
						$list[] = array(
							'source_id' => intval( $r->source_post_id ), 'title' => $src->post_title, 'language' => $r->lang,
							'changed_segments' => $mapped ? count( $plan['todo'] ) : null, 'of' => count( $plan['segments'] ),
							'tracked' => $mapped,
							'note' => $mapped ? null : 'translated before segment tracking; only a full retranslation can update it',
						);
					}
				}
				usort( $list, static function ( $a, $b ) {
					return intval( $b['tracked'] ) - intval( $a['tracked'] );
				} );
				$out['page'] = array_slice( $list, 0, $limit );
			}
			if ( $kind !== 'page' ) {
				$r = self::forward( 'get-outdated', $in );
				if ( is_wp_error( $r ) ) {
					$out['reader_error'] = $r->get_error_message();
				} else {
					$out = array_merge( $out, $r );
				}
			}
			return $out;
		} );
	}

	public static function get_source_content( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'get-source-content', $in );
			}
			$agent = isset( $in['agent'] ) ? substr( (string) $in['agent'], 0, 40 ) : 'agent';
			$token = isset( $in['claim_token'] ) ? (string) $in['claim_token'] : null;
			if ( ! empty( $in['request_key'] ) ) {
				$seen = get_transient( 'rbt_agent_req_' . md5( $in['request_key'] ) );
				if ( is_array( $seen ) ) {
					$in['source_id'] = $seen['source_id'];
					$in['language']  = $seen['language'];
					$token           = $seen['token'];
				}
			}
			if ( empty( $in['source_id'] ) ) {
				// The next page translation waiting: try candidates until a conditional UPDATE wins.
				$lang = isset( $in['language'] ) ? (string) $in['language'] : '';
				$sql  = 'SELECT * FROM ' . self::table() . " WHERE (status IN ('queued','failed') OR (status=%s AND updated_at < %s))" . ( $lang ? ' AND lang=%s' : '' ) . " ORDER BY (status='queued') DESC, created_at LIMIT 100";
				$args = $lang ? array( self::AGENT_STATUS, self::stale_mysql(), $lang ) : array( self::AGENT_STATUS, self::stale_mysql() );
				$row  = null;
				foreach ( $wpdb->get_results( $wpdb->prepare( $sql, $args ) ) as $candidate ) {
					try {
						$token = self::claim_row( $candidate, $agent );
						$row   = $candidate;
						break;
					} catch ( RuntimeException $e ) {
						continue; // another agent won it
					}
				}
				if ( ! $row ) {
					return array( 'kind' => 'page', 'claimed' => false, 'message' => 'No page translations are waiting.' );
				}
				$in['source_id'] = $row->source_post_id;
				$in['language']  = $row->lang;
				list( $src, $lang, $name ) = self::page_source( $in );
			} else {
				list( $src, $lang, $name ) = self::page_source( $in );
				// Unique (source, lang) key: a concurrent first claim cannot create two rows.
				$wpdb->query( $wpdb->prepare( 'INSERT IGNORE INTO ' . self::table() . " (source_post_id, lang, status, attempts, created_at, updated_at) VALUES (%d, %s, 'queued', 0, %s, %s)", $src->ID, $lang, self::now_mysql(), self::now_mysql() ) );
				$token = self::claim_row( self::row( $src->ID, $lang ), $agent, $token );
			}
			if ( ! empty( $in['request_key'] ) ) {
				set_transient( 'rbt_agent_req_' . md5( $in['request_key'] ), array( 'source_id' => $src->ID, 'language' => $lang, 'token' => $token ), self::CLAIM_TTL );
			}
			$row   = self::row( $src->ID, $lang );
			$state = self::with_page_lock( $src->ID, $lang, function () use ( $src, $lang, $row ) {
				$state = self::page_state( $src, $row, self::stage_load( $src->ID, $lang ) );
				if ( $state['invalidated'] ) {
					self::stage_store( $src->ID, $lang, $state['stage'] ); // English edited: forget those
				}
				return $state;
			} );
			$plan    = $state['plan'];
			$entries = $state['stage']['entries'];
			$paged   = isset( $in['after_segment'] ) || ! empty( $in['segment_limit'] ) || ! empty( $in['max_chars'] ) || isset( $in['segment_ids'] );
			$want    = isset( $in['segment_ids'] ) ? array_flip( self::parse_ids( $in['segment_ids'] ) ) : null;
			$after   = isset( $in['after_segment'] ) ? intval( $in['after_segment'] ) : -1;
			$limit   = ! empty( $in['segment_limit'] ) ? max( 1, intval( $in['segment_limit'] ) ) : PHP_INT_MAX;
			$max     = ! empty( $in['max_chars'] ) ? max( 500, intval( $in['max_chars'] ) ) : PHP_INT_MAX;
			$revise  = ! empty( $in['include_staged'] );
			$segments = array();
			$current  = array();
			$chars    = 0;
			$more     = false;
			$last     = null;
			foreach ( $plan['todo'] as $item ) {
				$m = intval( $item['marker'] );
				if ( $m <= $after || ( $want !== null && ! isset( $want[ $m ] ) ) ) {
					continue;
				}
				$is_staged = isset( $entries[ $item['key'] ] );
				if ( $is_staged && ! $revise ) {
					continue;
				}
				$len = mb_strlen( $item['text'] );
				if ( $segments && ( count( $segments ) >= $limit || $chars + $len > $max ) ) {
					$more = true;
					break;
				}
				$segments[ (string) $m ] = $item['text'];
				if ( $is_staged ) {
					$current[ (string) $m ] = $entries[ $item['key'] ]['text'];
				}
				$chars += $len;
				$last   = $m;
			}
			$out = array(
				'kind'            => 'page',
				'claimed'         => true,
				'claim_token'     => $token,
				'source_id'       => $src->ID,
				'language'        => $lang,
				'language_name'   => $name,
				'title'           => $src->post_title,
				'source_modified' => self::source_version( $src ),
				'segments'        => (object) $segments,
				'progress'        => array(
					'segments_total' => count( $state['all'] ),
					'done'           => count( $state['done'] ),
					'staged'         => count( $state['staged'] ),
					'remaining'      => count( $state['remaining'] ),
					'remaining_ids'  => self::ranges( $state['remaining'] ),
				),
				'unchanged_segments_reused' => count( $state['done'] ),
				'has_more'        => $more,
				'next_after_segment' => $more ? $last : null,
				'claim_expires'   => gmdate( 'c', time() + self::CLAIM_TTL ),
			);
			if ( $state['invalidated'] ) {
				$out['progress']['invalidated_staged'] = $state['invalidated'];
				$out['progress']['note'] = 'The English was edited: ' . $state['invalidated'] . ' staged segment(s) no longer matched it and were dropped.';
			}
			if ( $current ) {
				$out['staged_translations'] = (object) $current;
			}
			if ( $paged && $segments ) {
				$first = intval( array_key_first( $segments ) );
				for ( $i = $first - 2; $i >= 0; $i-- ) { // the English just before this batch, for context
					if ( self::has_text( $plan['segments'][ $i ] ) ) {
						$out['context_before'] = array( 'segment_id' => $i + 1, 'english' => self::plain( $plan['segments'][ $i ], 400 ) );
						break;
					}
				}
			}
			if ( ! isset( $in['after_segment'] ) ) {
				$out['instructions'] = self::page_instructions( $lang, $name );
			}
			$incremental = $paged || $state['staged'];
			$out['save_with'] = $incremental
				? 'save-segments source_id language source_modified claim_token segments={id: translation} for each batch; when remaining is 0, finalize-translation source_id language claim_token'
				: 'save-translation kind=page source_id language source_modified claim_token segments={every key above} (or, for a long page, batches with save-segments and then finalize-translation)';
			if ( ! $segments && ! $state['remaining'] && $state['staged'] ) {
				$out['message'] = 'Every segment is staged: call finalize-translation to check, assemble and publish the page.';
			}
			return $out;
		} );
	}

	public static function has_text( $segment ) {
		return (bool) self::t( 'segment_has_text', $segment );
	}

	public static function validate_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'validate-translation', $in );
			}
			list( , , , , $received, $errors, $missing, $staged ) = self::plan_page_save( $in );
			$all = $errors;
			foreach ( $missing as $m ) {
				$all[] = "segment {$m}: missing";
			}
			return array( 'valid' => empty( $all ), 'items' => count( $received ), 'from_staging' => $staged, 'errors' => $all );
		} );
	}

	public static function save_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'save-translation', $in );
			}
			return self::save_page( $in, false );
		} );
	}

	/**
	 * Stores a whole page translation: segments given in this call, the rest from staging.
	 * All-or-nothing; clears the staging and the claim when it succeeds.
	 */
	private static function save_page( array $in, $finalizing ) {
		$token  = isset( $in['claim_token'] ) ? (string) $in['claim_token'] : '';
		$replay = $token ? get_transient( 'rbt_agent_saved_' . md5( $token ) ) : false;
		try {
			self::held_row( isset( $in['source_id'] ) ? intval( $in['source_id'] ) : 0, isset( $in['language'] ) ? (string) $in['language'] : '', $token );
		} catch ( RuntimeException $e ) {
			if ( is_array( $replay ) ) {
				return $replay; // this very save already went through; the reply was lost
			}
			throw $e;
		}
		list( $src, $lang ) = self::page_source( $in );
		return self::with_page_lock( $src->ID, $lang, function () use ( $in, $token, $finalizing ) {
			list( $src, $lang, $row, $plan, $received, $errors, $missing, $staged ) = self::plan_page_save( $in );
			if ( $missing || $errors ) {
				if ( $finalizing ) {
					return array(
						'finalized'     => false,
						'complete'      => ! $missing,
						'remaining'     => count( $missing ),
						'remaining_ids' => self::ranges( $missing ),
						'errors'        => $errors,
						'message'       => $missing
							? 'Not every segment is translated yet; nothing was stored. Fetch the rest with get-source-content and stage them with save-segments.'
							: 'Some staged segments fail a check; nothing was stored. Correct them with save-segments (get-source-content include_staged=true shows them).',
					);
				}
				foreach ( $missing as $m ) {
					$errors[] = "segment {$m}: missing";
				}
				return array( 'saved' => 0, 'errors' => $errors );
			}
			$translated = self::t( 'assemble_segment_translation', $plan, $received );
			// Whole-page check: the assembled page has the English page's elements, in order.
			$tags = static function ( $html ) {
				return array_map( static function ( $t ) {
					return preg_replace( '/^<(\/?[a-z0-9:-]+).*$/s', '<$1>', $t );
				}, self::structure( $html ) );
			};
			$warnings = array();
			if ( $tags( $translated['content'] ) !== $tags( $src->post_content ) ) {
				$warnings[] = 'The assembled page\'s element sequence differs from the English page (WordPress may have filtered some markup); check the result.';
			}
			$settings = self::t( 'get_settings' );
			$publish  = ! isset( $in['publish'] ) || $in['publish'] !== false;
			if ( ! $publish ) {
				$settings['target_status'] = 'draft';
			}
			self::t( 'apply_translation_result', $row, $translated, $settings );
			$row = self::row( $src->ID, $lang );
			if ( $row->status !== 'completed' || ! $row->translated_post_id ) {
				throw new RuntimeException( 'RBT Translator did not store the translation.' );
			}
			delete_transient( self::claim_key( $row->id ) );
			delete_option( self::stage_option( $src->ID, $lang ) );
			$result = array(
				'saved'        => count( $received ),
				'from_staging' => $staged,
				'published'    => $publish,
				'post_id'      => intval( $row->translated_post_id ),
				'url'          => get_permalink( $row->translated_post_id ),
				'title'        => get_the_title( $row->translated_post_id ),
			);
			if ( $finalizing ) {
				$result = array( 'finalized' => true ) + $result;
			}
			if ( $warnings ) {
				$result['warnings'] = $warnings;
			}
			set_transient( 'rbt_agent_saved_' . md5( $token ), $result, self::CLAIM_TTL );
			return $result;
		} );
	}

	public static function save_segments( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in = self::input( $input );
			list( $src, $lang ) = self::page_source( $in );
			if ( empty( $in['source_modified'] ) ) {
				throw new InvalidArgumentException( 'source_modified (from get-source-content) is required.' );
			}
			if ( ! self::source_matches( $src, $in['source_modified'] ) ) {
				throw new InvalidArgumentException( 'The English page was edited after get-source-content (now ' . $src->post_modified . '), so segment IDs may have moved; nothing in this batch was saved. Call get-source-content again (same claim_token): segments already staged for unchanged paragraphs are kept.' );
			}
			$segments = isset( $in['segments'] ) && is_array( $in['segments'] ) ? $in['segments'] : array();
			if ( ! $segments ) {
				throw new InvalidArgumentException( 'segments is empty.' );
			}
			list( $row, $held ) = self::held_row( $src->ID, $lang, isset( $in['claim_token'] ) ? (string) $in['claim_token'] : '' );
			$agent = ! empty( $in['agent'] ) ? substr( (string) $in['agent'], 0, 40 ) : $held['agent'];
			$out   = self::with_page_lock( $src->ID, $lang, function () use ( $src, $lang, $row, $segments, $agent ) {
				$state = self::page_state( $src, $row, self::stage_load( $src->ID, $lang ) );
				$stage = $state['stage'];
				$todo  = array();
				foreach ( $state['plan']['todo'] as $item ) {
					$todo[ (string) intval( $item['marker'] ) ] = $item;
				}
				$saved    = array();
				$already  = array();
				$rejected = array();
				foreach ( $segments as $k => $text ) {
					$k = (string) $k;
					if ( ! isset( $todo[ $k ] ) ) {
						$rejected[ $k ] = array( in_array( intval( $k ), $state['done'], true ) && ctype_digit( $k )
							? 'already translated and unchanged since; nothing to do'
							: 'no such segment awaiting translation' );
						continue;
					}
					$item     = $todo[ $k ];
					$problems = self::check_item( $item, $text );
					if ( $problems ) {
						$rejected[ $k ] = $problems;
						continue;
					}
					$text = trim( (string) $text );
					if ( isset( $stage['entries'][ $item['key'] ] ) && $stage['entries'][ $item['key'] ]['text'] === $text ) {
						$already[] = intval( $k ); // a retried batch
						continue;
					}
					$stage['entries'][ $item['key'] ] = array( 'text' => $text, 'agent' => $agent, 'at' => gmdate( 'c' ) );
					$saved[] = intval( $k );
				}
				if ( $saved || $state['invalidated'] ) {
					self::stage_store( $src->ID, $lang, $stage );
				}
				$remaining = array();
				foreach ( $state['plan']['todo'] as $item ) {
					if ( ! isset( $stage['entries'][ $item['key'] ] ) ) {
						$remaining[] = intval( $item['marker'] );
					}
				}
				$out = array(
					'saved'          => count( $saved ),
					'saved_ids'      => self::ranges( $saved ),
					'already_saved'  => self::ranges( $already ),
					'rejected'       => (object) $rejected,
					'staged'         => count( $state['plan']['todo'] ) - count( $remaining ),
					'remaining'      => count( $remaining ),
					'remaining_ids'  => self::ranges( $remaining ),
					'complete'       => ! $remaining,
					'next'           => $remaining
						? 'get-source-content kind=page source_id language claim_token (with after_segment / segment_limit) for more, then save-segments'
						: 'finalize-translation source_id language claim_token',
				);
				if ( $state['invalidated'] ) {
					$out['invalidated_staged'] = $state['invalidated'];
				}
				return $out;
			} );
			self::renew_claim( $row, $held );
			$out['claim_expires'] = gmdate( 'c', time() + self::CLAIM_TTL );
			return $out;
		} );
	}

	public static function finalize_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in             = self::input( $input );
			$in['segments'] = array();
			return self::save_page( $in, true );
		} );
	}

	public static function get_page_progress( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in    = self::input( $input );
			$langs = self::t( 'languages' );
			unset( $langs['en'] );
			if ( ! empty( $in['language'] ) ) {
				list( $src, $lang, $name ) = self::page_source( $in );
				$langs = array( $lang => $name );
			} else {
				list( $src ) = self::page_source( array( 'source_id' => isset( $in['source_id'] ) ? $in['source_id'] : 0, 'language' => key( $langs ) ) );
			}
			$rows = array();
			foreach ( $wpdb->get_results( $wpdb->prepare( 'SELECT * FROM ' . self::table() . ' WHERE source_post_id=%d', $src->ID ) ) as $r ) {
				$rows[ $r->lang ] = $r;
			}
			$stale   = self::stale_mysql();
			$list    = array();
			$summary = array();
			$total   = null;
			foreach ( $langs as $code => $name ) {
				$row    = isset( $rows[ $code ] ) ? $rows[ $code ] : null;
				$st     = self::page_state( $src, $row, self::stage_load( $src->ID, $code ) ); // read-only: nothing stored
				$total  = count( $st['all'] );
				$post   = $row && $row->translated_post_id ? get_post( $row->translated_post_id ) : null;
				if ( ! $st['remaining'] && ! $st['staged'] ) {
					$state = $post ? 'complete' : 'not_started';
				} elseif ( $st['staged'] ) {
					$state = $st['remaining'] ? 'in_progress' : 'ready_to_finalize';
				} elseif ( $post ) {
					$state = empty( $st['plan']['map'] ) ? 'untracked' : 'outdated';
				} else {
					$state = 'not_started';
				}
				$summary[ $state ] = isset( $summary[ $state ] ) ? $summary[ $state ] + 1 : 1;
				$entry = array(
					'language'      => $code,
					'name'          => $name,
					'state'         => $state,
					'done'          => count( $st['done'] ),
					'staged'        => count( $st['staged'] ),
					'remaining'     => count( $st['remaining'] ),
					'completed_ids' => self::ranges( array_merge( $st['done'], $st['staged'] ) ),
					'staged_ids'    => self::ranges( $st['staged'] ),
					'remaining_ids' => self::ranges( $st['remaining'] ),
					'translation'   => $post ? array( 'post_id' => $post->ID, 'status' => $post->post_status ) : null,
				);
				if ( $st['invalidated'] ) {
					$entry['invalidated_staged'] = $st['invalidated'];
				}
				if ( ! empty( $st['stage']['updated'] ) && $st['staged'] ) {
					$entry['staged_updated'] = $st['stage']['updated'];
				}
				if ( $row && $row->status === self::AGENT_STATUS && $row->updated_at >= $stale ) {
					$held = get_transient( self::claim_key( $row->id ) );
					$entry['claimed_by']    = is_array( $held ) ? $held['agent'] : 'an agent';
					$entry['claim_expires'] = gmdate( 'c', strtotime( get_gmt_from_date( $row->updated_at ) . ' UTC' ) + self::CLAIM_TTL );
				}
				$list[] = $entry;
			}
			ksort( $summary );
			return array(
				'source_id'       => $src->ID,
				'title'           => $src->post_title,
				'source_modified' => self::source_version( $src ),
				'segments_total'  => $total,
				'ids'             => 'Segment IDs: 0 = title, then 1-based positions of the page\'s text segments; given as ranges like "1-40,42".',
				'summary'         => $summary,
				'languages'       => $list,
			);
		} );
	}

	public static function save_batch( $input = null ) {
		$in      = self::input( $input );
		$results = array();
		foreach ( (array) ( isset( $in['items'] ) ? $in['items'] : array() ) as $i => $item ) {
			$r = self::save_translation( is_array( $item ) ? $item : array() );
			$results[] = is_wp_error( $r ) ? array( 'index' => $i, 'error' => $r->get_error_message() ) : array( 'index' => $i ) + $r;
		}
		$ok = count( array_filter( $results, static function ( $r ) {
			return ! isset( $r['error'] ) && empty( $r['errors'] );
		} ) );
		return array( 'saved_items' => $ok, 'failed_items' => count( $results ) - $ok, 'results' => $results );
	}

	public static function publish_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'publish-translation', $in );
			}
			list( $src, $lang ) = self::page_source( $in );
			$row = self::row( $src->ID, $lang );
			if ( ! $row || ! $row->translated_post_id ) {
				throw new InvalidArgumentException( 'There is no translation to publish.' );
			}
			wp_update_post( array( 'ID' => intval( $row->translated_post_id ), 'post_status' => 'publish' ) );
			return array( 'published' => 1, 'url' => get_permalink( $row->translated_post_id ) );
		} );
	}

	public static function release_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'release-job', $in );
			}
			list( $src, $lang ) = self::page_source( $in );
			list( $row, $held ) = self::held_row( $src->ID, $lang, isset( $in['claim_token'] ) ? (string) $in['claim_token'] : '' );
			// Back to what it was: completed if a translation exists, else waiting (or failed).
			$status = $row->translated_post_id ? 'completed' : ( ! empty( $in['failed'] ) ? 'failed' : ( $held['prev'] === 'failed' ? 'failed' : 'queued' ) );
			$wpdb->update( self::table(), array( 'status' => $status, 'updated_at' => self::now_mysql() ), array( 'id' => $row->id ) );
			delete_transient( self::claim_key( $row->id ) );
			$kept = count( self::stage_load( $src->ID, $lang )['entries'] );
			if ( ! empty( $in['discard_staged'] ) ) {
				delete_option( self::stage_option( $src->ID, $lang ) );
				$kept = 0;
			}
			return array( 'source_id' => $src->ID, 'language' => $lang, 'status' => $status, 'staged_segments_kept' => $kept );
		} );
	}

	public static function get_translation( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in = self::input( $input );
			if ( self::kind( $in ) !== 'page' ) {
				return self::forward( 'get-translation', $in );
			}
			list( $src, $lang ) = self::page_source( $in );
			$row = self::row( $src->ID, $lang );
			if ( ! $row || ! $row->translated_post_id || ! get_post( $row->translated_post_id ) ) {
				return array( 'exists' => false, 'source_id' => $src->ID, 'language' => $lang, 'status' => $row ? $row->status : null );
			}
			$p = get_post( $row->translated_post_id );
			return array(
				'exists' => true, 'post_id' => $p->ID, 'status' => $p->post_status, 'url' => get_permalink( $p ),
				'title' => $p->post_title, 'content' => $p->post_content, 'last_translated' => $row->last_translated,
				'source_changed_since' => $src->post_modified > $row->last_translated,
			);
		} );
	}

	public static function get_glossary( $input = null ) {
		return self::wrap( function () use ( $input ) {
			return self::reader( 'get-glossary', self::input( $input ) );
		} );
	}

	public static function update_glossary( $input = null ) {
		return self::wrap( function () use ( $input ) {
			return self::reader( 'update-glossary', self::input( $input ) );
		} );
	}

	public static function get_progress( $input = null ) {
		return self::wrap( function () use ( $input ) {
			global $wpdb;
			$in   = self::input( $input );
			$kind = self::kind( $in );
			$out  = array();
			if ( ( ! $kind || $kind === 'page' ) && empty( $in['book'] ) ) {
				$settings = self::t( 'get_settings' );
				$rows = $wpdb->get_results( 'SELECT lang, status, COUNT(*) n FROM ' . self::table() . ' GROUP BY lang, status', ARRAY_A );
				$by   = array();
				foreach ( $rows as $r ) {
					$by[ $r['lang'] ][ $r['status'] ] = intval( $r['n'] );
				}
				ksort( $by );
				$out['page'] = array( 'mode' => isset( $settings['model_provider'] ) ? $settings['model_provider'] : 'gemini', 'by_language' => $by );
			}
			if ( $kind !== 'page' ) {
				$r = self::forward( 'get-progress', $in );
				if ( is_wp_error( $r ) ) {
					$out['reader_error'] = $r->get_error_message();
				} else {
					$out['reader'] = $r;
				}
			}
			return $out;
		} );
	}

	// ── Scholarship (read-only; forwarded to the reader) ─────────────────────

	private static function lookup( $ability, $input ) {
		return self::wrap( function () use ( $ability, $input ) {
			return self::reader( $ability, self::input( $input ) );
		} );
	}

	public static function scholarship_get_verse( $input = null ) {
		return self::lookup( 'get-verse', $input );
	}

	public static function scholarship_get_chapter( $input = null ) {
		return self::lookup( 'get-chapter', $input );
	}

	public static function scholarship_search_hebrew( $input = null ) {
		return self::lookup( 'search-hebrew', $input );
	}

	public static function scholarship_search_greek( $input = null ) {
		return self::lookup( 'search-greek', $input );
	}

	public static function scholarship_get_lexeme( $input = null ) {
		return self::lookup( 'get-lexeme', $input );
	}

	public static function scholarship_get_occurrences( $input = null ) {
		return self::lookup( 'get-occurrences', $input );
	}

	public static function scholarship_get_footnotes( $input = null ) {
		return self::lookup( 'get-footnotes', $input );
	}

	public static function scholarship_get_revisions( $input = null ) {
		return self::lookup( 'get-revisions', $input );
	}

	/** The reader's rules and glossary, plus the Methodology page that explains them. */
	public static function scholarship_get_translation_rules( $input = null ) {
		return self::wrap( function () use ( $input ) {
			$in       = self::input( $input );
			$glossary = self::reader( 'get-glossary', ! empty( $in['language'] ) ? array( 'language' => (string) $in['language'] ) : array() );
			if ( is_wp_error( $glossary ) ) {
				return $glossary;
			}
			$out = array(
				'principle' => 'The RBT is translated from its own English, never from another Bible. Its unusual wording is deliberate: keep it. The scholarship abilities (get-verse, get-lexeme, get-occurrences) explain the English; they are not a licence to re-translate the Hebrew or Greek.',
				'rules'     => isset( $glossary['rules'] ) ? $glossary['rules'] : null,
				'glossary'  => $glossary,
			);
			unset( $out['glossary']['rules'] );
			if ( ! isset( $in['include_methodology'] ) || $in['include_methodology'] !== false ) {
				$page = get_post( self::METHODOLOGY_PAGE );
				if ( $page && $page->post_status === 'publish' ) {
					$text = self::plain( $page->post_content, 12000 );
					$out['methodology'] = array(
						'title'     => $page->post_title,
						'url'       => get_permalink( $page ),
						'text'      => $text,
						'truncated' => mb_substr( $text, -1 ) === '…',
					);
				}
			}
			return $out;
		} );
	}
}

RBT_MCP_Bridge::init();
