import { Component, type ReactNode } from "react";
import { Button, Empty } from "./ui";

/** A mistake in one page must not leave an empty window: in the installed app
 *  there is no address bar to reload with. */
export class ErrorBoundary extends Component<
  { children: ReactNode },
  { broken: boolean }
> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="page page-form">
        <div className="pad" role="alert">
          <Empty title="This page stopped working">
            Your data is safe. Reload to carry on; if it keeps happening, open
            another page first.
          </Empty>
        </div>
        <Button onClick={() => window.location.reload()}>Reload the page</Button>
      </div>
    );
  }
}
