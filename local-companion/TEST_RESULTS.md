# Prototype verification

Development host: Linux, Python 3.12.16. Real Git repository operations and host telemetry executed in disposable temporary workspaces. Windows app launches, the native destructive Recycle Bin operation, and the cloud provider were mocked. No real drive or Recycle Bin was deleted. Streamlit, microphone capture, text-to-speech and live cloud authentication could not be run on the development host; verify on the target Windows machine. The FastAPI interface was exercised through TestClient.

## Automated result

```text
test_missing_git_identity (test_agent.DemoTests.test_missing_git_identity) ... ok
test_mock_cloud_native_function_calls_and_failure (test_agent.DemoTests.test_mock_cloud_native_function_calls_and_failure) ... ok
test_scenario_5_real_telemetry (test_agent.DemoTests.test_scenario_5_real_telemetry) ... ok
test_scenario_7_recycle_bin_mock_native_api (test_agent.DemoTests.test_scenario_7_recycle_bin_mock_native_api) ... ok
test_scenario_8_real_disposable_simulation (test_agent.DemoTests.test_scenario_8_real_disposable_simulation) ... ok
test_scenarios_1_2_3_real_files_and_git (test_agent.DemoTests.test_scenarios_1_2_3_real_files_and_git) ... ok
test_scenarios_4_6_mocked_windows_launch (test_agent.DemoTests.test_scenarios_4_6_mocked_windows_launch) ... ok
test_token_protected_api (test_agent.DemoTests.test_token_protected_api) ... /opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/site-packages/fastapi/testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
  from starlette.testclient import TestClient as TestClient  # noqa
ok
test_tool_validation_and_stop_on_failure (test_agent.DemoTests.test_tool_validation_and_stop_on_failure) ... ok
test_categories (test_permission_manager.PermissionTests.test_categories) ... ok
test_changed_target_refused (test_permission_manager.PermissionTests.test_changed_target_refused) ... ok
test_overwrite_append_and_expiration (test_permission_manager.PermissionTests.test_overwrite_append_and_expiration) ... ok
test_single_use_exact_operation (test_permission_manager.PermissionTests.test_single_use_exact_operation) ... ok
test_symlink_and_hardlink (test_permission_manager.PermissionTests.test_symlink_and_hardlink) ... ok
test_workspace_resolution_and_blocked_paths (test_permission_manager.PermissionTests.test_workspace_resolution_and_blocked_paths) ... ok

----------------------------------------------------------------------
Ran 15 tests in 1.929s

OK

```
