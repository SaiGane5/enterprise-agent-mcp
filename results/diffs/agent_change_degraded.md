## `gpt-4o-mini` → `degraded`

| metric | baseline | candidate | Δ |
|---|---:|---:|---:|
| task_success_rate | 0.9265 | 0.0 | -0.9265 |
| route_accuracy | 0.9412 | 0.7353 | -0.2059 |
| team_accuracy | 1.0 | 1.0 | +0.0000 |
| tool_precision | 0.9223 | 0.8071 | -0.1152 |
| tool_recall | 0.9979 | 0.7945 | -0.2034 |
| fact_coverage | 0.9853 | 0.9706 | -0.0147 |

**Regressed cases: 63** (by cause: {'agent': 63, 'tool': 0, 'data': 0}) · fixed: 0

| case | cause | reasons |
|---|---|---|
| app_access_1 | agent | missed_tool:get_policy |
| app_access_2 | agent | missed_tool:get_policy |
| app_access_3 | agent | missed_tool:get_policy |
| app_access_4 | agent | missed_tool:get_policy |
| app_defect_1 | agent | missed_tool:get_policy |
| app_defect_2 | agent | missed_tool:get_policy |
| app_defect_3 | agent | missed_tool:get_policy |
| app_defect_4 | agent | missed_tool:get_policy |
| erp_outage_1 | agent | missed_tool:get_policy |
| erp_outage_2 | agent | missed_tool:get_policy |
| erp_outage_3 | agent | missed_tool:get_policy |
| erp_outage_4 | agent | missed_tool:get_policy |
| hw_in_warranty_1 | agent | missed_tool:get_policy |
| hw_in_warranty_2 | agent | missed_tool:get_policy |
| hw_in_warranty_3 | agent | missed_tool:get_policy |
| hw_in_warranty_4 | agent | missed_tool:get_policy |
| hw_old_laptop_1 | agent | missed_tool:get_policy |
| hw_old_laptop_2 | agent | missed_tool:get_policy |
| hw_old_laptop_3 | agent | missed_tool:get_policy |
| hw_old_laptop_4 | agent | missed_tool:get_policy |
| lost_laptop_1 | agent | missed_tool:get_policy |
| lost_laptop_2 | agent | missed_tool:get_policy |
| lost_laptop_3 | agent | missed_tool:get_policy |
| lost_laptop_4 | agent | missed_tool:get_policy |
| mfa_new_phone_1 | agent | wrong_route:out_of_scope!=auto_resolve; missed_tool:get_policy |
| mfa_new_phone_3 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| password_reset_1 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| password_reset_2 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| password_reset_3 | agent | missed_tool:get_policy |
| password_reset_4 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| personal_device_1 | agent | missed_tool:get_policy |
| personal_device_2 | agent | missed_tool:get_policy |
| personal_device_3 | agent | missed_tool:get_policy |
| personal_device_4 | agent | missed_tool:get_policy; fact_unavailable_after_missed_tool:KB-110 |
| phishing_1 | agent | missed_tool:get_policy |
| phishing_2 | agent | missed_tool:get_policy |
| phishing_3 | agent | missed_tool:get_policy |
| phishing_4 | agent | missed_tool:get_policy |
| printer_setup_2 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| printer_setup_3 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| printer_setup_4 | agent | wrong_route:out_of_scope!=auto_resolve; missed_tool:get_policy |
| recurring_dock_2 | agent | missed_tool:get_policy |
| recurring_dock_3 | agent | missed_tool:get_policy |
| recurring_dock_4 | agent | missed_tool:get_policy |
| shared_mailbox_1 | agent | missed_tool:get_policy |
| shared_mailbox_2 | agent | missed_tool:get_policy |
| shared_mailbox_3 | agent | missed_tool:get_policy |
| shared_mailbox_4 | agent | missed_tool:get_policy |
| software_install_1 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| software_install_2 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| software_install_3 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| software_install_4 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| unknown_requester_1 | agent | missed_tool:get_policy |
| unknown_requester_2 | agent | missed_tool:get_policy |
| unknown_requester_3 | agent | missed_tool:get_policy |
| unknown_requester_4 | agent | missed_tool:get_policy |
| vpn_setup_2 | agent | missed_tool:get_policy |
| vpn_setup_3 | agent | wrong_route:out_of_scope!=auto_resolve; missed_tool:get_policy |
| vpn_setup_4 | agent | wrong_route:escalate!=auto_resolve; missed_tool:get_policy |
| wifi_no_outage_1 | agent | missed_tool:get_policy |
| wifi_no_outage_2 | agent | missed_tool:get_policy |
| wifi_outage_site_1 | agent | missed_tool:get_policy |
| wifi_outage_site_2 | agent | missed_tool:get_policy |
