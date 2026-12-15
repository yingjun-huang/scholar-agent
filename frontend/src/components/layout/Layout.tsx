import { useState } from 'react';
import { Sidebar } from './Sidebar';
import { ChatWindow } from '../chat/ChatWindow';
import { LibraryPage } from '../library/LibraryPage';
import { WritingPage } from '../writing/WritingPage';

export type View = 'library' | 'chat' | 'writing';

export function Layout() {
  const [currentView, setCurrentView] = useState<View>('library');

  return (
    <div className="app-shell">
      <div className="app-frame">
        <Sidebar currentView={currentView} onNavigate={setCurrentView} />
        <main className="main-canvas">
          {currentView === 'library' && <LibraryPage onNavigate={setCurrentView} />}
          {currentView === 'chat' && <ChatWindow onNavigate={setCurrentView} />}
          {currentView === 'writing' && <WritingPage />}
        </main>
      </div>
    </div>
  );
}
