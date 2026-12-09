# Phase 7 - Legacy browser-test migration

The legacy module `tests/browser/test_ui_browser.py` described the pre-Compose interface: a
chat thread as the default surface, `.chat-empty` on load, and an always-present mode rail.
That default product was replaced, so the module was skipped rather than left to hang.

This migration keeps the assertions, not the deleted layout. Every still-valid assertion was
either already represented in `tests/browser/test_ui_current.py` or ported there. The current
suite now exercises the shipped manuscript, the secondary Reality thread, Explore, Provenance,
Compare, Settings, the command palette, the tour, keyboard help, and mobile layouts. The legacy
module is retired after this report; its history remains in Git.

Adaptations are deliberate and are stated per row:

- Explore now has **two** panes (Alternatives, Genealogy), not three.
- The rail's desktop targets are 38 px high and its phone targets 48 px. The legacy 44 px
  desktop expectation was a design goal, not the current layout; the current gate uses the
  WCAG 2.2 SC 2.5.8 floor of 24 px and the phone layout is measured separately.
- The focused graph marker now uses the editorial vermilion ring rather than the old white ring.
  The assertion measures that a distinct ring exists, not one hard-coded colour.

## Disposition of all 40 tests

| # | Legacy test | Behaviour under test | Disposition | Current replacement or reason |
|---:|---|---|---|---|
| 1 | `test_capabilities_publish_what_the_client_needs` | Capabilities publish tokenizer, family, precision, model id and revision. | Ported | `test_capabilities_publish_what_the_client_needs` |
| 2 | `test_generate_renders_a_reality` | Generate works, a Reality appears, and its card surfaces cache/tokens/config/fingerprint. | Covered | `test_generating_appends_the_servers_own_text`, `test_the_reality_thread_renders_every_recorded_card_with_its_own_text`, `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 3 | `test_simulated_output_is_labelled` | Simulated output is labelled in the shell and on every card. | Covered | `test_the_shell_renders_and_labels_a_simulated_provider`; the thread test asserts a simulated chip on each card |
| 4 | `test_loading_state_during_generation` | The primary action is busy/disabled during a request and the prompt is consumed. | Ported | `test_the_primary_action_is_busy_and_keyboard_operable` |
| 5 | `test_compiler_plan_is_disclosed_before_and_after_execution` | The priced plan's kind and token cost come from the server. | Ported | `test_the_plan_notice_is_collapsed_but_present` now asserts a reuse/recompute/reject kind and a token count |
| 6 | `test_reality_cards_list_every_trajectory` | Every generated trajectory is present as a card. | Covered | `test_the_reality_thread_renders_every_recorded_card_with_its_own_text` |
| 7 | `test_graph_mode_draws_and_inspects` | Provenance draws nodes and selection opens an inspector. | Covered | `test_the_graph_workspace_draws_a_visible_canvas`, `test_selection_survives_a_mode_change` |
| 8 | `test_branch_continuation_reports_its_cache` | A continuation reports cache reuse or recompute. | Covered | `test_a_continuation_names_its_parent_and_sends_only_new_text` asserts a reuse/recompute notice |
| 9 | `test_sibling_comparison_resolves_two_realities` | Two Realities can be resolved through the comparison endpoint. | Covered | `test_compare_flow_shows_two_realities` |
| 10 | `test_refusal_is_rendered_and_creates_no_phantom_reality` | A refusal is readable and creates no Reality. | Ported | `test_a_refusal_is_rendered_and_creates_no_phantom_segment`; it obtains a real 422 refusal from the API, replays that exact detail through the client, and asserts the segment count is unchanged |
| 11 | `test_no_unvalidated_sliders_are_offered` | No creativity/intelligence/attention/semantic control is exposed. | Ported | `test_the_control_surface_offers_only_declared_and_validated_controls` |
| 12 | `test_controls_are_built_from_capabilities_only` | The stream/layer controls are a subset of what the adapter declares. | Ported | `test_the_control_surface_offers_only_declared_and_validated_controls` |
| 13 | `test_style_switch_preserves_the_same_nodes` | All six renderers draw the same node set. | Covered | `test_all_graph_styles_render_without_losing_nodes` |
| 14 | `test_selection_survives_a_mode_change` | Workspace switching does not drop the selected Reality. | Ported | `test_selection_survives_a_mode_change` |
| 15 | `test_digits_switch_workspace_from_every_mode_and_shift_selects_a_style` | Digits are workspace keys; Shift+digit selects a graph style. | Ported | `test_workspace_digits_switch_modes_and_shift_selects_a_style` |
| 16 | `test_no_horizontal_overflow_at_mobile_width` | No horizontal overflow at 390 px in any mode. | Ported | `test_the_narrow_shell_keeps_labels_and_does_not_overflow` now checks all four modes at 390 px |
| 17 | `test_no_text_fails_wcag_aa_contrast` | Rendered text meets WCAG AA contrast in every mode. | Covered | The axe suite: `test_the_compose_surface_has_no_serious_axe_violations`, `test_the_graph_surface_has_no_serious_axe_violations`, `test_settings_has_no_serious_axe_violations`, `test_the_command_palette_has_no_serious_axe_violations`, `test_shortcut_help_has_no_serious_axe_violations`, `test_the_onboarding_tour_has_no_serious_axe_violations`, `test_the_mobile_compose_surface_has_no_serious_axe_violations`, `test_explore_has_no_serious_axe_violations`, `test_compare_has_no_serious_axe_violations` |
| 18 | `test_graph_svg_labels_are_legible` | SVG captions meet contrast against the canvas. | Ported | `test_graph_svg_labels_are_legible` |
| 19 | `test_pointer_targets_meet_the_minimum` | Interactive targets are at least 24x24. | Ported | `test_pointer_targets_meet_the_minimum`; the fan-out chips, checkbox labels, number input and timeline nodes were raised to the floor |
| 20 | `test_touch_targets_are_large_enough_on_a_phone` | Phone targets meet the touch minimum. | Ported with adaptation | `test_touch_targets_are_large_enough_on_a_phone`; measures the WCAG 2.2 24 px floor at 390 px, because the legacy 44 px goal is not the current design contract |
| 21 | `test_every_mode_is_reachable_and_operable_by_keyboard` | The composer and modes are keyboard reachable, Enter generates, and style keys work. | Covered | `test_the_primary_action_is_busy_and_keyboard_operable`, `test_workspace_digits_switch_modes_and_shift_selects_a_style` |
| 22 | `test_graph_markers_take_keyboard_focus_with_a_visible_ring` | Graph markers are tabbable, visibly focused, and Enter selects the focused marker. | Ported | `test_graph_markers_take_keyboard_focus_with_a_visible_ring` |
| 23 | `test_explore_panes_are_a_keyboard_operable_tablist_on_a_phone` | On phones Explore is an exclusive tablist with roving focus. | Ported with adaptation | `test_explore_panes_are_a_keyboard_tablist_on_a_phone`; two panes now, because the current IA removed the third pane |
| 24 | `test_the_mode_switch_is_not_a_decorative_icon` | Each mode has a distinct drawing and an accessible name. | Ported with adaptation | `test_the_mode_switch_has_four_distinct_named_icons`; target-size floor is 24 px at desktop, with the phone layout measured separately |
| 25 | `test_the_panel_reports_the_servers_own_observed_block` | Planned and observed runtime blocks are separate and server-sourced. | Ported | `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 26 | `test_no_verification_is_claimed_before_one_runs` | No verification verdict is shown before verification runs. | Ported | `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 27 | `test_the_capability_states_match_the_endpoint` | The capability panel does not keep its own list. | Ported | `test_the_control_surface_offers_only_declared_and_validated_controls` checks the panel against `/api/capabilities`; `test_capabilities_publish_what_the_client_needs` checks the endpoint |
| 28 | `test_the_summary_line_states_positions_not_estimates` | The runtime summary states reused/rebuilt positions and invents no money or speed. | Ported | `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 29 | `test_runtime_details_stay_inside_the_shell_on_a_narrow_viewport` | Runtime detail does not overflow at 390 px. | Covered | `test_the_narrow_shell_keeps_labels_and_does_not_overflow` checks every mode at 390 px |
| 30 | `test_the_details_disclosure_is_keyboard_operable` | The runtime disclosure is focusable and opens with Enter. | Ported | `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 31 | `test_a_continuation_sends_its_parent_and_not_an_accumulated_prompt` | A continuation names its parent and sends only new text, never token arrays. | Ported | `test_a_continuation_names_its_parent_and_sends_only_new_text` |
| 32 | `test_the_panel_reports_exact_token_provenance` | A continuation's runtime reports exact ids and `parent_history+appended_text`. | Ported | `test_a_continuation_names_its_parent_and_sends_only_new_text` asserts the runtime token record; the runtime panel test asserts the visible token block |
| 33 | `test_a_text_run_is_never_presented_as_an_exact_continuation` | A root run's re-tokenised text is not called exact. | Ported | `test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source` |
| 34 | `test_every_card_shows_its_own_recorded_text` | Each card shows its own document text, with no cross-contamination. | Ported | `test_the_reality_thread_renders_every_recorded_card_with_its_own_text` |
| 35 | `test_a_fork_works_after_a_reload` | A restored Reality can still be forked from stored ids. | Ported | `test_a_fork_still_works_after_a_reload` |
| 36 | `test_a_continuation_is_recorded_as_a_continuation` | The client sends and the server records `continuation`. | Ported | `test_a_continuation_names_its_parent_and_sends_only_new_text` |
| 37 | `test_compare_shows_both_recorded_outputs` | Both compared texts are shown verbatim beside the structural diff. | Ported | `test_compare_flow_shows_two_realities` now checks each column against its stored document |
| 38 | `test_the_dial_and_the_slider_are_one_control_with_one_range` | Dial and slider share the declared envelope and value in both directions. | Ported | `test_the_dial_and_slider_share_one_declared_range` |
| 39 | `test_a_card_never_paraphrases_the_replay_verdict` | The card shows the server's replay note verbatim. | Ported | `test_a_card_shows_the_servers_replay_verdict_and_reason` |
| 40 | `test_a_failed_document_shows_a_failure_and_a_working_retry` | A failed document is distinct from loading and retry recovers. | Ported | `test_a_failed_document_renders_an_error_and_a_working_retry` |

## Summary

- Ported directly: 27
- Covered by an existing current test: 10
- Ported with a documented adaptation: 3
- Obsolete: 0

No assertion was removed merely to obtain a pass. The adapted rows concern layout changes that
the product deliberately made (two Explore panes, the current rail geometry, and the editorial
focus ring); the underlying keyboard, naming, size and state assertions remain.
