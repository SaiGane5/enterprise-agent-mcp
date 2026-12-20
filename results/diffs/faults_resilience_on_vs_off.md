## `faults-resilience-on` → `faults-resilience-off`

| metric | baseline | candidate | Δ |
|---|---:|---:|---:|
| task_success_rate | 0.9265 | 0.3676 | -0.5589 |
| route_accuracy | 0.9412 | 0.6324 | -0.3088 |
| team_accuracy | 1.0 | 0.8947 | -0.1053 |
| tool_precision | 0.9223 | 0.9056 | -0.0167 |
| tool_recall | 0.9979 | 0.888 | -0.1099 |
| fact_coverage | 0.9853 | 0.6078 | -0.3775 |

**Regressed cases: 38** (by cause: {'agent': 0, 'tool': 38, 'data': 0}) · fixed: 0

| case | cause | reasons |
|---|---|---|
| app_access_2 | tool | get_policy:UPSTREAM_UNAVAILABLE; search_policies:TIMEOUT |
| app_access_3 | tool | create_escalation:TIMEOUT; search_policies:AUTH_FAILED; search_policies:MALFORMED_DATA |
| app_defect_1 | tool | get_ticket:UPSTREAM_UNAVAILABLE |
| app_defect_3 | tool | create_escalation:UPSTREAM_UNAVAILABLE; get_policy:AUTH_FAILED; search_policies:UPSTREAM_UNAVAILABLE |
| app_defect_4 | tool | check_service_status:MALFORMED_DATA; get_policy:AUTH_FAILED; search_policies:UPSTREAM_UNAVAILABLE |
| erp_outage_4 | tool | get_ticket:UPSTREAM_UNAVAILABLE |
| hw_in_warranty_1 | tool | list_assets:UPSTREAM_UNAVAILABLE |
| hw_in_warranty_3 | tool | list_assets:UPSTREAM_UNAVAILABLE; lookup_employee:UPSTREAM_UNAVAILABLE |
| hw_old_laptop_1 | tool | list_assets:TIMEOUT |
| hw_old_laptop_3 | tool | list_assets:UPSTREAM_UNAVAILABLE |
| hw_old_laptop_4 | tool | list_assets:MALFORMED_DATA |
| lost_laptop_1 | tool | create_escalation:UPSTREAM_UNAVAILABLE; list_assets:UPSTREAM_UNAVAILABLE; lookup_employee:UPSTREAM_UNAVAILABLE |
| lost_laptop_3 | tool | get_ticket:UPSTREAM_UNAVAILABLE |
| lost_laptop_4 | tool | list_assets:TIMEOUT; search_policies:AUTH_FAILED |
| password_reset_1 | tool | get_policy:MALFORMED_DATA; lookup_employee:UPSTREAM_UNAVAILABLE |
| password_reset_2 | tool | get_ticket:TIMEOUT |
| password_reset_3 | tool | get_policy:MALFORMED_DATA; search_policies:AUTH_FAILED |
| password_reset_4 | tool | create_escalation:TIMEOUT; get_policy:MALFORMED_DATA; lookup_employee:UPSTREAM_UNAVAILABLE |
| personal_device_4 | tool | search_policies:UPSTREAM_UNAVAILABLE |
| phishing_1 | tool | get_ticket:TIMEOUT |
| printer_setup_2 | tool | get_policy:MALFORMED_DATA; lookup_employee:MALFORMED_DATA; search_policies:TIMEOUT |
| printer_setup_3 | tool | get_policy:MALFORMED_DATA; lookup_employee:UPSTREAM_UNAVAILABLE |
| printer_setup_4 | tool | get_policy:MALFORMED_DATA; search_policies:AUTH_FAILED |
| recurring_dock_2 | tool | search_tickets:MALFORMED_DATA |
| recurring_dock_4 | tool | list_assets:UPSTREAM_UNAVAILABLE; lookup_employee:UPSTREAM_UNAVAILABLE; search_policies:TIMEOUT; search_policies:UPSTREAM_UNAVAILABLE |
| shared_mailbox_1 | tool | search_policies:MALFORMED_DATA; search_policies:UPSTREAM_UNAVAILABLE |
| shared_mailbox_4 | tool | search_policies:AUTH_FAILED; search_policies:UPSTREAM_UNAVAILABLE |
| software_install_1 | tool | get_policy:AUTH_FAILED; get_policy:UPSTREAM_UNAVAILABLE |
| software_install_2 | tool | get_policy:AUTH_FAILED; get_policy:UPSTREAM_UNAVAILABLE |
| software_install_3 | tool | get_policy:UPSTREAM_UNAVAILABLE; lookup_employee:MALFORMED_DATA; search_policies:AUTH_FAILED |
| software_install_4 | tool | get_policy:UPSTREAM_UNAVAILABLE; lookup_employee:UPSTREAM_UNAVAILABLE; search_policies:AUTH_FAILED; search_tickets:UPSTREAM_UNAVAILABLE |
| unknown_requester_1 | tool | get_policy:UPSTREAM_UNAVAILABLE; lookup_employee:MALFORMED_DATA; search_policies:MALFORMED_DATA |
| unknown_requester_3 | tool | create_escalation:TIMEOUT; get_policy:AUTH_FAILED; get_policy:UPSTREAM_UNAVAILABLE |
| vpn_setup_2 | tool | check_service_status:UPSTREAM_UNAVAILABLE; get_policy:AUTH_FAILED |
| vpn_setup_3 | tool | get_policy:AUTH_FAILED; get_policy:UPSTREAM_UNAVAILABLE |
| vpn_setup_4 | tool | get_ticket:UPSTREAM_UNAVAILABLE |
| wifi_outage_site_1 | tool | get_ticket:TIMEOUT |
| wifi_outage_site_2 | tool | lookup_employee:MALFORMED_DATA |
