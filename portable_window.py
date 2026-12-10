"""macOS chart window backed by the system WebKit, with no browser address bar."""
import sys


def frame_for_screen(x,y,width,height):
    return (x+4,y+4,max(1,width-8),max(1,height-8))


def create(url='http://127.0.0.1:8000/', *, show=True):
    if sys.platform!='darwin':raise ValueError('Native chart window requires macOS')
    from AppKit import (NSApplication,NSApplicationActivationPolicyRegular,NSWindow,NSWindowStyleMaskTitled,
        NSWindowStyleMaskClosable,NSWindowStyleMaskMiniaturizable,NSWindowStyleMaskResizable,
        NSBackingStoreBuffered,NSScreen,NSMenu,NSMenuItem,NSViewWidthSizable,NSViewHeightSizable,
        NSAlert,NSAlertFirstButtonReturn,NSTextField,NSOpenPanel,NSModalResponseOK,NSWorkspace,
        NSAppearance,NSAppearanceNameDarkAqua)
    from Foundation import NSObject,NSURL,NSURLRequest,NSMakeRect
    from WebKit import WKWebView,WKWebViewConfiguration,WKNavigationActionPolicyAllow,WKNavigationActionPolicyCancel
    import objc

    # Formal protocol encodings identify a block argument but do not provide
    # its callable signature when Python implements the delegate. Register the
    # callback signatures explicitly before creating the delegate class.
    callbacks={
        b'webView:decidePolicyForNavigationAction:decisionHandler:':(4,[b'q']),
        b'webView:runJavaScriptAlertPanelWithMessage:initiatedByFrame:completionHandler:':(5,[]),
        b'webView:runJavaScriptConfirmPanelWithMessage:initiatedByFrame:completionHandler:':(5,[objc._C_NSBOOL]),
        b'webView:runJavaScriptTextInputPanelWithPrompt:defaultText:initiatedByFrame:completionHandler:':(6,[b'@']),
        b'webView:runOpenPanelWithParameters:initiatedByFrame:completionHandler:':(5,[b'@']),
    }
    for selector,(argument,types) in callbacks.items():
        arguments={0:{'type':b'^v'}}
        arguments.update({index:{'type':kind} for index,kind in enumerate(types,1)})
        objc.registerMetaDataForSelector(b'ChartDelegate',selector,{'arguments':{argument:{'callable':{'retval':{'type':b'v'},'arguments':arguments}}}})

    # Keep delegates alive for exactly the lifetime of the window.
    class ChartDelegate(NSObject, protocols=[objc.protocolNamed('WKNavigationDelegate'),objc.protocolNamed('WKUIDelegate'),objc.protocolNamed('NSApplicationDelegate')]):
        @objc.python_method
        def setup(self,view,exit_on_close):self.view=view;self.ready=False;self.exit_on_close=exit_on_close
        def applicationShouldTerminateAfterLastWindowClosed_(self,application):return self.exit_on_close
        def applicationShouldHandleReopen_hasVisibleWindows_(self,application,visible):
            self.view.window().makeKeyAndOrderFront_(None);application.activateIgnoringOtherApps_(True);return True
        def webView_didFinishNavigation_(self,view,navigation):self.ready=True
        def webView_decidePolicyForNavigationAction_decisionHandler_(self,view,action,decision):
            destination=action.request().URL()
            if destination.scheme()=='about' or destination.host() in ('127.0.0.1','localhost'):
                decision(WKNavigationActionPolicyAllow)
            else:
                NSWorkspace.sharedWorkspace().openURL_(destination);decision(WKNavigationActionPolicyCancel)
        def webView_didFailProvisionalNavigation_withError_(self,view,navigation,error):
            if error.code()==-999:return
            view.loadHTMLString_baseURL_('<html><body style="background:#111;color:#ddd;font:16px -apple-system;padding:36px"><h2>Trading Indicator</h2><p>Starting the chart service…</p><script>setTimeout(()=>location.href="'+url+'",1500)</script></body></html>',NSURL.URLWithString_(url))
        def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self,view,message,frame,completion):
            alert=NSAlert.alloc().init();alert.setMessageText_(str(message));alert.addButtonWithTitle_('OK');alert.runModal();completion()
        def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self,view,message,frame,completion):
            alert=NSAlert.alloc().init();alert.setMessageText_(str(message));alert.addButtonWithTitle_('OK');alert.addButtonWithTitle_('Cancel');completion(alert.runModal()==NSAlertFirstButtonReturn)
        def webView_runJavaScriptTextInputPanelWithPrompt_defaultText_initiatedByFrame_completionHandler_(self,view,prompt,default,frame,completion):
            alert=NSAlert.alloc().init();alert.setMessageText_(str(prompt));alert.addButtonWithTitle_('OK');alert.addButtonWithTitle_('Cancel')
            field=NSTextField.alloc().initWithFrame_(NSMakeRect(0,0,300,24));field.setStringValue_(default or '');alert.setAccessoryView_(field)
            completion(field.stringValue() if alert.runModal()==NSAlertFirstButtonReturn else None)
        def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self,view,parameters,frame,completion):
            panel=NSOpenPanel.openPanel();panel.setCanChooseDirectories_(False);panel.setAllowsMultipleSelection_(parameters.allowsMultipleSelection())
            completion(panel.URLs() if panel.runModal()==NSModalResponseOK else None)

    application=NSApplication.sharedApplication();application.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    menu=NSMenu.alloc().init();application.setMainMenu_(menu)
    root=NSMenuItem.alloc().init();root.setTitle_('Trading Indicator');menu.addItem_(root);appmenu=NSMenu.alloc().initWithTitle_('Trading Indicator');root.setSubmenu_(appmenu)
    appmenu.addItemWithTitle_action_keyEquivalent_('Quit chart window','terminate:','q')
    edit=NSMenuItem.alloc().init();edit.setTitle_('Edit');menu.addItem_(edit);submenu=NSMenu.alloc().initWithTitle_('Edit');edit.setSubmenu_(submenu)
    for title,action,key in [('Undo','undo:','z'),('Cut','cut:','x'),('Copy','copy:','c'),('Paste','paste:','v'),('Select All','selectAll:','a')]:
        submenu.addItemWithTitle_action_keyEquivalent_(title,action,key)
    frame=NSScreen.mainScreen().visibleFrame();x,y,w,h=frame_for_screen(frame.origin.x,frame.origin.y,frame.size.width,frame.size.height)
    style=NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskMiniaturizable|NSWindowStyleMaskResizable
    window=NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(NSMakeRect(x,y,w,h),style,NSBackingStoreBuffered,False)
    window.setFrame_display_(NSMakeRect(x,y,w,h),False);window.setTitle_('Trading Indicator');window.setReleasedWhenClosed_(False)
    window.setAppearance_(NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua))
    configuration=WKWebViewConfiguration.alloc().init()
    view=WKWebView.alloc().initWithFrame_configuration_(window.contentView().bounds(),configuration)
    view.setAutoresizingMask_(NSViewWidthSizable|NSViewHeightSizable);window.setContentView_(view)
    window.makeFirstResponder_(view)
    delegate=ChartDelegate.alloc().init();delegate.setup(view,show)
    application.setDelegate_(delegate);view.setNavigationDelegate_(delegate);view.setUIDelegate_(delegate)
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))
    if show:
        window.makeKeyAndOrderFront_(None);application.activateIgnoringOtherApps_(True)
    return application,window,view,delegate


def open_chart():
    application,window,view,delegate=create()
    application.run()


def smoke():
    """Native hidden WebKit navigation and JavaScript execution; no user profile."""
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    import time
    from Foundation import NSRunLoop,NSDate,NSDefaultRunLoopMode
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body=b'<html><title>Native chart smoke</title><body><script>window.nativeSmoke=42</script></body></html>'
            self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        app,window,view,delegate=create(f'http://127.0.0.1:{server.server_port}/',show=False)
        values=[];deadline=time.monotonic()+30
        while not delegate.ready and time.monotonic()<deadline:
            NSRunLoop.currentRunLoop().runMode_beforeDate_(NSDefaultRunLoopMode,NSDate.dateWithTimeIntervalSinceNow_(.05))
        assert delegate.ready,'Native WebKit did not finish local navigation'
        view.evaluateJavaScript_completionHandler_('window.nativeSmoke',lambda result,error:values.append((result,error)))
        while not values and time.monotonic()<deadline:
            NSRunLoop.currentRunLoop().runMode_beforeDate_(NSDefaultRunLoopMode,NSDate.dateWithTimeIntervalSinceNow_(.05))
        assert values and values[0]==(42,None),'Native chart JavaScript failed'
        window.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
