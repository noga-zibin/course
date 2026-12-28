import {PagedScrollView} from './PagedScrollView';
import React, {type ReactNode} from 'react';
import {Platform, ScrollView, StatusBar, StyleSheet, View, useWindowDimensions} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';
import {copyText, getDirection} from '../platform/i18n';
import {colors, pagePadding, Title} from './components';
import {ChatViewport} from './ChatViewport';
import {pageLabels} from './pageLabels';
import type {CatalogViewport} from './catalog-viewport';

type Page = Exclude<keyof typeof pageLabels, 'account' | 'notifications'>;

const pageGap = 22;

type Props = {
  toolbar: ReactNode;
  headerHeight: number;
  page: Page | null;
  hidePageTitle?: boolean;
  children: ReactNode;
  overlays: ReactNode;
  topBanner?: ReactNode;
  callHeight: number;
  matchBoard?: boolean;
  matchChat?: boolean;
  scrollRef: React.RefObject<React.ComponentRef<typeof ScrollView> | null>;
  catalog: CatalogViewport;
};

// The toolbar positions itself in window coordinates, outside the safe area.
// Detail views keep their own controls. Chats and Calls scroll their lists
// independently of a conversation or call details beside them.
export function PageLayout({toolbar,headerHeight,page,hidePageTitle,children,overlays,topBanner,callHeight,matchBoard,matchChat,scrollRef,catalog}: Props) {
  const games = page === 'games';
  const clearance = headerHeight > 0 && <View style={{height:headerHeight}}/>;
  return <>
    <SafeAreaView style={{flex:1,backgroundColor:colors.background,direction:getDirection()}}>
      <StatusBar barStyle="light-content"/>
      {page !== 'chats' && <>{clearance}{topBanner}</>}
      <View style={[styles.frame,{marginBottom:Platform.OS==='web'?0:callHeight}]}>
        {page === 'chats' ? <ChatViewport callHeight={callHeight}>
          {clearance}
          {topBanner}
          <View style={[styles.list,styles.column]}>{children}</View>
        </ChatViewport> : matchBoard ? <ChatViewport callHeight={matchChat?callHeight:0} keyboardEnabled={matchChat} topOffset={headerHeight}>
          {children}
        </ChatViewport> : page === 'calls' ?
          <View style={[styles.list,{marginBottom:Platform.OS==='web'?callHeight:0}]}>{children}</View>
        : page ? <PagedScrollView key={page} ref={scrollRef} style={styles.scroll}
          keyboardShouldPersistTaps="handled" scrollEventThrottle={32}
          onLayout={games ? event=>catalog.resize(event.nativeEvent.layout.height) : undefined}
          onScroll={games ? ({nativeEvent})=>catalog.update(nativeEvent.contentOffset.y,nativeEvent.layoutMeasurement.height) : undefined}>
          <PageContent page={page} hideTitle={hidePageTitle}>{children}</PageContent>
        </PagedScrollView> : children}
      </View>
      {overlays}
    </SafeAreaView>
    {toolbar}
  </>;
}

// Keep the title in the same scroll surface as its content, including in
// the left column of a split chat. No per-screen title or margin overrides.
export function PageContent({page,hideTitle,children}: {page: Page; hideTitle?: boolean; children: ReactNode}) {
  const padding = pagePadding(useWindowDimensions().width);
  return <View testID="page-content" style={[styles.column,{padding,paddingTop:padding+pageGap,gap:pageGap}]}>
    {!hideTitle&&<View testID="page-title"><Title>{page==='record'?copyText('My Achievements'):pageLabels[page]()}</Title></View>}
    {children}
  </View>;
}

const styles = StyleSheet.create({
  frame:{flex:1,minHeight:0,flexDirection:'row'},
  list:{flex:1,minWidth:0,minHeight:0},
  scroll:{flex:1,minWidth:0},
  column:{width:'100%',maxWidth:1240,alignSelf:'center'},
});
