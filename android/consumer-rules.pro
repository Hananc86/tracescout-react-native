# Rules for the application's own shrinker, shipped inside the library.
#
# The SDK depends on androidx.work 2.9.1. Two things in it are created through a
# no-argument constructor by reflection, and its own rules keep the class but do
# not name the constructor. Recent R8 no longer infers one from the other, so a
# minified application crashed at launch in androidx.startup. Expo SDK 58
# minifies release builds by default.
-keep class androidx.work.impl.WorkDatabase_Impl { <init>(); }
-keep class * extends androidx.work.InputMerger { <init>(); }

# A screen's layout names each view by its class, so that a replay can tell an
# image or an input from a box. Without this a minified application reports
# names such as "hc2". Names only: unused views are still removed. What is
# masked or excluded does not depend on these names.
-keepnames class com.facebook.react.views.** extends android.view.View
