import { Component, type ReactNode } from "react";

interface ErrorBoundaryState {
  error: Error | null;
}

// Without this, an uncaught error anywhere in the tree (like the
// window.pywebview.api-not-ready-yet bug this caught) renders nothing at
// all - just a blank panel with no clue why. This turns that into a visible
// message instead.
export default class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="panel panel--crashed">
          <p>Something broke: {this.state.error.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}
