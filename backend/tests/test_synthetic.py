"""Synthetic data only (F-01-T10, TR-SEC-10)."""


def test_generated_mobiles_use_the_test_prefix(world):
    for user in world.users.values():
        assert user.mobile.startswith("90000") and len(user.mobile) == 10


def test_world_has_isolated_branch_users(world):
    a1, a2 = world.branches
    assert world.users["admin"].all_branches
    assert not world.users[f"desk_{a1.code}"].all_branches
