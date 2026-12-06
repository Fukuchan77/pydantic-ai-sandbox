@id("permit_standard_tool")
permit(
    principal is Harness::User,
    action == Harness::Action::"invoke_tool",
    resource is Harness::Tool
) when {
    context.amount_minor <= 100000 &&
    (context.user_role == "support" || context.user_role == "admin")
};

@id("forbid_unlisted_recipient")
forbid(
    principal is Harness::User,
    action == Harness::Action::"invoke_tool",
    resource is Harness::Tool
) when {
    context.recipient_in_allowlist == false
};

@id("forbid_high_value_wire_transfer")
forbid(
    principal is Harness::User,
    action == Harness::Action::"invoke_tool",
    resource == Harness::Tool::"wire_transfer"
) when {
    context.amount_minor > 50000
};
