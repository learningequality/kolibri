import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import ProgressIcon from '../ProgressIcon';

const { inProgressLabel$, completedLabel$ } = coreStrings;

const renderComponent = props => {
  return render(ProgressIcon, {
    props,
  });
};

describe('ProgressIcon Component', () => {
  it('should be empty when progress is < 0', () => {
    const { container } = renderComponent({
      // Causes a validation error
      progress: -1.0,
    });
    expect(screen.queryByLabelText(inProgressLabel$())).not.toBeInTheDocument();
    expect(screen.queryByLabelText(completedLabel$())).not.toBeInTheDocument();
    expect(container.querySelector('svg')).not.toBeInTheDocument();
    // Tooltip content is not asserted here because KTooltip still displays the
    // completed label on hover even when no icon is rendered.
  });

  it('should show an in-progress icon when progress is between 0 and 1', async () => {
    renderComponent({
      progress: 0.1,
    });
    const icon = screen.getByLabelText(inProgressLabel$());
    expect(icon).toBeInTheDocument();
    expect(screen.queryByText(inProgressLabel$())).not.toBeInTheDocument();
    await userEvent.hover(icon);
    const tooltip = await screen.findByText(inProgressLabel$());
    expect(tooltip).toHaveClass('k-tooltip');
  });

  it('should show a completed icon when progress is exactly 1', async () => {
    renderComponent({
      progress: 1.0,
    });
    const icon = screen.getByLabelText(completedLabel$());
    expect(icon).toBeInTheDocument();
    expect(screen.queryByText(completedLabel$())).not.toBeInTheDocument();
    await userEvent.hover(icon);
    const tooltip = await screen.findByText(completedLabel$());
    expect(tooltip).toHaveClass('k-tooltip');
  });

  it('should show a completed icon when progress is greater than 1', async () => {
    renderComponent({
      progress: 2.0,
    });
    const icon = screen.getByLabelText(completedLabel$());
    expect(icon).toBeInTheDocument();
    expect(screen.queryByText(completedLabel$())).not.toBeInTheDocument();
    await userEvent.hover(icon);
    const tooltip = await screen.findByText(completedLabel$());
    expect(tooltip).toHaveClass('k-tooltip');
  });
});
