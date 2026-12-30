import { FolderPlus, Upload, RefreshCw, LayoutGrid, List } from "lucide-react";
import { Button } from "@/components/ui";
import { PillButton, RoundButton } from "@/components/look";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { ConfirmActionDialog } from "./files/ConfirmActionDialog";
import { NameDialog } from "./files/NameDialog";
import { DocViewer } from "@/apps/ProjectsApp/files/DocViewer";
import { useFilesApp } from "./files/use-files-app";
import { useFilesMenus } from "./files/use-files-menus";
import { RecycleBinView } from "./files/RecycleBinView";
import { FilesSidebar } from "./files/FilesSidebar";
import { FilesBrowserView } from "./files/FilesBrowserView";
import { workspaceUploadUrl } from "./files/files-utils";
export { isText, isImage, isMedia, handlerAppForFile } from "./files/files-utils";

export function FilesApp({
  windowId: _windowId,
  rootPath,
  path: initialPath,
}: { windowId: string; rootPath?: string; path?: string }) {
  const {
    isMobile, currentPath, location, sharedFolders, builtInLocations, agents, agentsExpanded, setAgentsExpanded,
    viewMode, setViewMode, loading, error, setError, notice, setNotice, stats, dragging, uploading, sharedExpanded, setSharedExpanded,
    selectedLocation, setSelectedLocation, clipboard, setClipboard, confirmAction, setConfirmAction, nameAsk, setNameAsk, docViewer, setDocViewer,
    trash, reviewStates, fileInputRef, cycleDocReview, isWritable, canReadAndDelete, locationTitle,
    fetchFiles, navigateTo, goUp, createFolder, handleUpload, handleDelete, askDelete, renameFile, handlePaste,
    onDragEnter, onDragLeave, onDragOver, onDrop, pathSegments, sortedFiles, onSelectLocation, openRecycle,
  } = useFilesApp({ rootPath, path: initialPath });
  const handleNewFolder = () => setNameAsk({ file: null });
  const canUpload = workspaceUploadUrl(location, "") !== null;

  /* ---- Toolbar actions (shared between mobile and desktop) ---- */
  const toolbarActions = (
    <>
      {isWritable && (
        <Button
          variant="ghost"
          size="icon"
          onClick={handleNewFolder}
          className="h-11 w-11 md:h-8 md:w-8"
          aria-label="New folder"
          title="New folder"
        >
          <FolderPlus size={14} />
        </Button>
      )}

      {/* Rendered only where workspaceUploadUrl has an upload endpoint for this
          location; where it returns null the button would only look pressed and
          do nothing. */}
      {canUpload && (
        isMobile
          ? <RoundButton icon={Upload} label="Upload file" primary onClick={() => fileInputRef.current?.click()} />
          : <PillButton icon={Upload} accessibleName="Upload file" variant="primary" onClick={() => fileInputRef.current?.click()}>Upload</PillButton>
      )}
      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => {
          void handleUpload(e.target.files);
          e.target.value = ""; // the same file can be chosen again
        }}
        aria-label="File upload input"
      />

      <Button
        variant="ghost"
        size="icon"
        onClick={() => fetchFiles(currentPath)}
        className="h-11 w-11 md:h-8 md:w-8"
        aria-label="Refresh file list"
      >
        <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
      </Button>

      <div className="flex items-center rounded-lg bg-shell-surface overflow-hidden">
        <Button
          variant="ghost"
          size="icon"
          onClick={() => setViewMode("grid")}
          className={`h-11 w-11 rounded-none md:h-8 md:w-8 ${viewMode === "grid" ? "bg-accent/20 text-accent hover:bg-accent/25" : ""}`}
          aria-label="Grid view"
          aria-pressed={viewMode === "grid"}
        >
          <LayoutGrid size={14} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => setViewMode("list")}
          className={`h-11 w-11 rounded-none md:h-8 md:w-8 ${viewMode === "list" ? "bg-accent/20 text-accent hover:bg-accent/25" : ""}`}
          aria-label="List view"
          aria-pressed={viewMode === "list"}
        >
          <List size={14} />
        </Button>
      </div>
    </>
  );

  /* ---- Sidebar (list pane) ---- */
  const sidebarUI = (
    <FilesSidebar
      isMobile={isMobile}
      location={location}
      currentPath={currentPath}
      builtInLocations={builtInLocations}
      sharedFolders={sharedFolders}
      sharedExpanded={sharedExpanded}
      setSharedExpanded={setSharedExpanded}
      agents={agents}
      agentsExpanded={agentsExpanded}
      setAgentsExpanded={setAgentsExpanded}
      stats={stats}
      isWritable={isWritable}
      onSelectLocation={onSelectLocation}
      onOpenRecycle={openRecycle}
      onNewFolder={handleNewFolder}
    />
  );

  /* ---- Recycle bin UI ---- */
  const recycleBinUI = (
    <RecycleBinView
      trash={trash}
      isMobile={isMobile}
      onAskPurge={(group, item) => setConfirmAction({ kind: "purge", path: item.path, run: () => trash.purge(group, item) })}
      onAskEmpty={(count) => setConfirmAction({ kind: "empty", count, run: () => trash.emptyMine() })}
    />
  );

  const { openFile, buildFileMenu, buildEmptyMenu } = useFilesMenus({
    location, currentPath, canReadAndDelete, isWritable, clipboard, fileInputRef,
    navigateTo, setError, setDocViewer, handleRename: (file) => setNameAsk({ file }), handleNewFolder, handlePaste, askDelete, setClipboard,
  });

  /* ---- Main file browser (detail pane) ---- */
  const mainContentUI = (
    <FilesBrowserView
      isMobile={isMobile}
      location={location}
      locationTitle={locationTitle}
      currentPath={currentPath}
      pathSegments={pathSegments}
      navigateTo={navigateTo}
      goUp={goUp}
      sortedFiles={sortedFiles}
      loading={loading}
      uploading={uploading}
      error={error}
      setError={setError}
      notice={notice}
      onDismissNotice={() => setNotice(null)}
      onOpenRecycle={openRecycle}
      dragging={dragging}
      viewMode={viewMode}
      canReadAndDelete={canReadAndDelete}
      canUpload={canUpload}
      clipboard={clipboard}
      reviewStates={reviewStates}
      toolbarActions={toolbarActions}
      onDragEnter={onDragEnter}
      onDragLeave={onDragLeave}
      onDragOver={onDragOver}
      onDrop={onDrop}
      emptyMenuItems={buildEmptyMenu}
      fileMenuItems={buildFileMenu}
      openFile={openFile}
      askDelete={askDelete}
      onCycleDocReview={cycleDocReview}
      onRetry={() => fetchFiles(currentPath)}
    />
  );

  const dialogs = (
    <>
      {confirmAction && (
        <ConfirmActionDialog
          action={confirmAction}
          onClose={() => setConfirmAction(null)}
          onDeleteFile={(file) => handleDelete(file.path)}
        />
      )}
      {nameAsk && (
        <NameDialog
          title={nameAsk.file ? "Rename" : "New folder"}
          action={nameAsk.file ? "Rename" : "Create"}
          initial={nameAsk.file?.name}
          onSubmit={(name) => (nameAsk.file ? renameFile(nameAsk.file, name) : createFolder(name))}
          onClose={() => setNameAsk(null)}
        />
      )}
    </>
  );

  /* ---- Root layout ---- */
  if (docViewer) {
    return (
      <DocViewer
        url={docViewer.url}
        title={docViewer.title}
        onClose={() => setDocViewer(null)}
      />
    );
  }

  return (
    <div className="flex h-full bg-shell-bg text-shell-text text-sm overflow-hidden max-md:[&_button:not([role=switch])]:min-h-11">
      <MobileSplitView
        list={sidebarUI}
        detail={location === "recycle" ? recycleBinUI : mainContentUI}
        selectedId={selectedLocation}
        onBack={() => setSelectedLocation(null)}
        listTitle="Files"
        detailTitle={locationTitle}
        listWidth={336}
      />
      {dialogs}
    </div>
  );
}
