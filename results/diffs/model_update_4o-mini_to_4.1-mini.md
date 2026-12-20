## `gpt-4o-mini` → `gpt-4.1-mini`

| metric | baseline | candidate | Δ |
|---|---:|---:|---:|
| task_success_rate | 0.9265 | 0.9706 | +0.0441 |
| route_accuracy | 0.9412 | 1.0 | +0.0588 |
| team_accuracy | 1.0 | 0.9737 | -0.0263 |
| tool_precision | 0.9223 | 0.9171 | -0.0052 |
| tool_recall | 0.9979 | 0.9939 | -0.0040 |
| fact_coverage | 0.9853 | 0.9779 | -0.0074 |

**Regressed cases: 2** (by cause: {'agent': 2, 'tool': 0, 'data': 0}) · fixed: 5

| case | cause | reasons |
|---|---|---|
| personal_device_4 | agent | missed_tool:get_policy; fact_unavailable_after_missed_tool:KB-110 |
| wifi_no_outage_2 | agent | wrong_team:desktop_support!=network_ops; missed_tool:get_policy; fact_unavailable_after_missed_tool:network_ops |

Fixed: mfa_new_phone_2, mfa_new_phone_4, printer_setup_1, recurring_dock_1, vpn_setup_1
