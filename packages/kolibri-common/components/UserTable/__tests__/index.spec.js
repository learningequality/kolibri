import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import { UserKinds } from 'kolibri/constants';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import UserTable from '../index';

const { fullNameLabel$, usernameLabel$, facilityCoachLabel$, learnerLabel$ } = coreStrings;
const { role$, selectAllLabel$ } = createTranslator(UserTable.name, UserTable.$trs);

const renderComponent = (props = {}) => {
  return render(UserTable, {
    props: {
      users: [],
      ...props,
    },
  });
};

const TEST_USERS = [
  {
    id: 'id-learner',
    full_name: 'Learner Full Name',
    kind: UserKinds.LEARNER,
    username: 'username-learner',
  },
  {
    id: 'id-coach',
    full_name: 'Coach Full Name',
    kind: UserKinds.COACH,
    username: 'username-coach',
  },
];

describe('UserTable', () => {
  it('smoke test', () => {
    renderComponent();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it("doesn't show the select all checkbox by default", () => {
    renderComponent();
    expect(screen.queryByRole('checkbox', { name: selectAllLabel$() })).not.toBeInTheDocument();
  });

  it('shows full name header', () => {
    renderComponent();
    const fullNameHeader = screen.getByRole('columnheader', { name: fullNameLabel$() });
    const fullNameText = within(fullNameHeader).getByText(fullNameLabel$());
    expect(fullNameText).toBeVisible();
    expect(fullNameText).not.toHaveClass('visuallyhidden');
  });

  it('shows username header', () => {
    renderComponent();
    const usernameHeader = screen.getByRole('columnheader', { name: usernameLabel$() });
    expect(usernameHeader).toBeInTheDocument();
    expect(usernameHeader).not.toHaveClass('visuallyhidden');
  });

  it('renders role header but it is visually hidden', () => {
    renderComponent();
    const roleHeader = screen.getByTestId('roleHeader');
    expect(roleHeader).toHaveTextContent(role$());
    expect(roleHeader).toHaveClass('visuallyhidden');
  });

  describe('when there are no users', () => {
    it("shows an empty message when it's provided", () => {
      const EMPTY_MESSAGE = 'There are no users';
      const { container } = renderComponent({ emptyMessage: EMPTY_MESSAGE });
      expect(container).toHaveTextContent(EMPTY_MESSAGE);
    });
  });

  describe('when there are some users', () => {
    it('shows full names', () => {
      renderComponent({ users: TEST_USERS });
      const fullNames = screen.getAllByTestId('fullName');
      expect(fullNames).toHaveLength(2);
      expect(fullNames[0]).toHaveTextContent(TEST_USERS[0].full_name);
      expect(fullNames[1]).toHaveTextContent(TEST_USERS[1].full_name);
    });

    it('shows usernames', () => {
      renderComponent({ users: TEST_USERS });
      const usernames = screen.getAllByTestId('username');
      expect(usernames).toHaveLength(2);
      expect(usernames[0]).toHaveTextContent(TEST_USERS[0].username);
      expect(usernames[1]).toHaveTextContent(TEST_USERS[1].username);
    });

    it("doesn't show checkboxes or radio buttons to select users by default", () => {
      renderComponent({ users: TEST_USERS });
      expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
      expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    });

    it('shows the user role badge for users who are not learners', () => {
      renderComponent({ users: TEST_USERS });
      const userRoleBadges = screen.getAllByTestId('userRoleBadge');
      expect(userRoleBadges).toHaveLength(1);
      expect(userRoleBadges[0]).toHaveTextContent(facilityCoachLabel$());
    });

    it('renders user role labels but they are visually hidden', () => {
      renderComponent({ users: TEST_USERS });
      const userRoleLabels = screen.getAllByTestId('userRoleLabel');
      expect(userRoleLabels).toHaveLength(2);
      expect(userRoleLabels[0]).toHaveTextContent(learnerLabel$());
      expect(userRoleLabels[0]).toHaveClass('visuallyhidden');
      expect(userRoleLabels[1]).toHaveTextContent(facilityCoachLabel$());
      expect(userRoleLabels[1]).toHaveClass('visuallyhidden');
    });
  });

  describe('when users are selectable and multiple selection is allowed', () => {
    it('shows the select all checkbox', () => {
      renderComponent({ selectable: true, value: [] });
      expect(screen.getByRole('checkbox', { name: selectAllLabel$() })).toBeInTheDocument();
    });

    it('the select all checkbox is disabled when there are no users', () => {
      renderComponent({ selectable: true, value: [] });
      expect(screen.getByRole('checkbox', { name: selectAllLabel$() })).toBeDisabled();
    });

    it('the select all checkbox is enabled by default when there are some users', () => {
      renderComponent({ users: TEST_USERS, selectable: true, value: [] });
      expect(screen.getByRole('checkbox', { name: selectAllLabel$() })).toBeEnabled();
    });

    it("the select all checkbox is disabled when 'disabled' is truthy", () => {
      renderComponent({ users: TEST_USERS, selectable: true, value: [], disabled: true });
      expect(screen.getByRole('checkbox', { name: selectAllLabel$() })).toBeDisabled();
    });

    describe('checking the select all checkbox', () => {
      it("emits the 'input' event with all users in its payload", async () => {
        const { emitted } = renderComponent({ users: TEST_USERS, selectable: true, value: [] });
        await userEvent.click(screen.getByRole('checkbox', { name: selectAllLabel$() }));
        expect(emitted().input).toHaveLength(1);
        expect(emitted().input[0][0]).toEqual(['id-learner', 'id-coach']);
      });

      // see commit 6a060ba
      it("preserves users that were previously in 'value' in the payload", async () => {
        const { emitted } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          value: ['id-to-be-preserved'],
        });
        await userEvent.click(screen.getByRole('checkbox', { name: selectAllLabel$() }));
        expect(emitted().input).toHaveLength(1);
        expect(emitted().input[0][0]).toEqual(['id-to-be-preserved', 'id-learner', 'id-coach']);
      });
    });

    describe('unchecking the select all checkbox', () => {
      it("emits the 'input' event with no users in its payload", async () => {
        const { emitted, updateProps } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          value: [],
        });
        const selectAllCheckbox = screen.getByRole('checkbox', { name: selectAllLabel$() });
        await userEvent.click(selectAllCheckbox);
        await updateProps({ value: ['id-learner', 'id-coach'] });
        await userEvent.click(selectAllCheckbox);
        expect(emitted().input).toHaveLength(2);
        expect(emitted().input[1][0]).toEqual([]);
      });

      // see commit 6a060ba
      it("preserves users that were previously in 'value' in the payload", async () => {
        const { emitted, updateProps } = renderComponent({
          selectable: true,
          value: ['id-to-be-preserved'],
          users: TEST_USERS,
        });
        const selectAllCheckbox = screen.getByRole('checkbox', { name: selectAllLabel$() });
        await userEvent.click(selectAllCheckbox);
        await updateProps({ value: ['id-to-be-preserved', 'id-learner', 'id-coach'] });
        await userEvent.click(selectAllCheckbox);
        expect(emitted().input).toHaveLength(2);
        expect(emitted().input[1][0]).toEqual(['id-to-be-preserved']);
      });
    });

    it('shows checkboxes to select users', () => {
      renderComponent({ users: TEST_USERS, selectable: true, value: [] });
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[0].full_name) }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[1].full_name) }),
      ).toBeInTheDocument();
    });

    it('checkboxes to select users are enabled by default', () => {
      renderComponent({ users: TEST_USERS, selectable: true, value: [] });
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[0].full_name) }),
      ).toBeEnabled();
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[1].full_name) }),
      ).toBeEnabled();
    });

    it("checkboxes to select users are disabled when 'disabled' is truthy", () => {
      renderComponent({ users: TEST_USERS, selectable: true, value: [], disabled: true });
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[0].full_name) }),
      ).toBeDisabled();
      expect(
        screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[1].full_name) }),
      ).toBeDisabled();
    });

    describe('checking a user checkbox', () => {
      it("emits the 'input' event with the user in the payload", async () => {
        const { emitted } = renderComponent({ users: TEST_USERS, selectable: true, value: [] });
        await userEvent.click(
          screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[1].full_name) }),
        );
        expect(emitted().input).toHaveLength(1);
        expect(emitted().input[0][0]).toEqual(['id-coach']);
      });

      // see commit 6a060ba
      it("preserves users that were previously in 'value' in the payload", async () => {
        const { emitted } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          value: ['id-to-be-preserved'],
        });
        await userEvent.click(
          screen.getByRole('checkbox', { name: new RegExp(TEST_USERS[1].full_name) }),
        );
        expect(emitted().input).toHaveLength(1);
        expect(emitted().input[0][0]).toEqual(['id-to-be-preserved', 'id-coach']);
      });
    });

    describe('unchecking a user checkbox', () => {
      it("emits the 'input' event with the user removed from the payload", async () => {
        const { emitted, updateProps } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          value: [],
        });
        const coachCheckbox = screen.getByRole('checkbox', {
          name: new RegExp(TEST_USERS[1].full_name),
        });
        // First click selects the user
        await userEvent.click(coachCheckbox);
        await updateProps({ value: ['id-coach'] }); // Simulate parent update
        // Second click unselects the user
        await userEvent.click(coachCheckbox);
        expect(emitted().input).toHaveLength(2);
        expect(emitted().input[1][0]).toEqual([]);
      });

      it("preserves users that were previously in 'value' in the payload", async () => {
        const { emitted, updateProps } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          value: ['id-to-be-preserved'],
        });
        const coachCheckbox = screen.getByRole('checkbox', {
          name: new RegExp(TEST_USERS[1].full_name),
        });
        // First click adds "id-coach"
        await userEvent.click(coachCheckbox);
        await updateProps({ value: ['id-to-be-preserved', 'id-coach'] }); // Parent update
        // Second click removes "id-coach"
        await userEvent.click(coachCheckbox);
        expect(emitted().input).toHaveLength(2);
        expect(emitted().input[1][0]).toEqual(['id-to-be-preserved']);
      });
    });
  });

  describe('when users are selectable and multiple selection is not allowed', () => {
    it("doesn't show the select all checkbox", () => {
      renderComponent({ selectable: true, enableMultipleSelection: false, value: [] });
      expect(screen.queryByRole('checkbox', { name: selectAllLabel$() })).not.toBeInTheDocument();
    });

    it('shows radio buttons to select users', () => {
      renderComponent({
        users: TEST_USERS,
        selectable: true,
        enableMultipleSelection: false,
        value: [],
      });
      expect(screen.getAllByRole('radio')).toHaveLength(2);
    });

    it('radio buttons to select users are enabled by default', () => {
      renderComponent({
        users: TEST_USERS,
        selectable: true,
        enableMultipleSelection: false,
        value: [],
      });
      const radioButtons = screen.getAllByRole('radio');
      expect(radioButtons[0]).toBeEnabled();
      expect(radioButtons[1]).toBeEnabled();
    });

    it("radio buttons to select users are disabled when 'disabled' is truthy", () => {
      renderComponent({
        users: TEST_USERS,
        selectable: true,
        enableMultipleSelection: false,
        value: [],
        disabled: true,
      });
      const radioButtons = screen.getAllByRole('radio');
      expect(radioButtons[0]).toBeDisabled();
      expect(radioButtons[1]).toBeDisabled();
    });

    describe('checking a radio button', () => {
      it("emits the 'input' event with the user in the payload", async () => {
        const { emitted } = renderComponent({
          users: TEST_USERS,
          selectable: true,
          enableMultipleSelection: false,
          value: [],
        });
        const radioButtons = screen.getAllByRole('radio');
        await userEvent.click(radioButtons[1]);
        // KRadioButton emits `change` on both @click.stop="toggleCheck" and @change="update",
        // so a real click emits `input` twice with the same selected user payload.
        expect(emitted().input).toEqual([[['id-coach']], [['id-coach']]]);
      });
    });
  });
});
