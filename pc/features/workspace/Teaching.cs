using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    sealed partial class Workspace {
        partial void InitTeaching(){
            ActionButton("Teach",TeachEdits,moreActions);
            ActionButton("Recipes",UseRecipe,moreActions);
        }
        void TeachEdits(){
            var view=Sheet("Teach an edit");
            var pane=new DockPanel{Margin=Theme.WindowPad};view.Content=pane;
            DockTop(pane,Ui.Text("Teach an edit",Theme.SayLarge,Token.Ink));
            DockTop(pane,Ui.FactLine("Edit a copy, then capture each change. Use {{input}} or a field like {{input:owner}} in the original line or its replacement."));
            var name=Ui.TextField("Recipe name",60);DockTop(pane,Ui.Field("Recipe name",name));
            var sample=Ui.TextArea("Example text",32000);sample.Height=Double.NaN;
            string initial=editor.Text,previous=initial;sample.Text=initial;
            var lesson=new Notebook.Lesson();
            var rules=ReadBox("Captured changes","");
            var info=Ui.Note("Only the captured rules will be saved. Remove sensitive text before saving.");
            var lower=new StackPanel();DockPanel.SetDock(lower,Dock.Bottom);pane.Children.Add(lower);
            var buttons=new WrapPanel{Margin=Theme.Above};lower.Children.Add(buttons);lower.Children.Add(info);
            buttons.Children.Add(Ui.Secondary("Capture step","Capture step",delegate{
                try{
                    if(lesson.Steps.Count==12)throw new ArgumentException("This recipe has reached twelve steps.");
                    var step=Notebook.Step.Learn(previous,sample.Text);
                    lesson.Steps.Add(step);
                    try{lesson.Fields();}
                    catch(ArgumentException){lesson.Steps.RemoveAt(lesson.Steps.Count-1);throw;}
                    previous=sample.Text;
                    rules.Text=lesson.Describe();rules.ScrollToEnd();
                    info.Text="Check the captured text before saving. Make another edit to add a step.";
                }catch(ArgumentException ex){info.Text=ex.Message;}
            }));
            buttons.Children.Add(Ui.Plain("Start over","Reset sample and rules",delegate{
                lesson.Steps.Clear();rules.Clear();sample.Text=previous=initial;
                info.Text="The sample has been reset.";
            }));
            buttons.Children.Add(Ui.Primary("Save recipe","Save recipe",delegate{
                try{
                    if(sample.Text!=previous){info.Text="Capture the last edit first.";return;}
                    lesson.Name=name.Text.Trim();
                    var example=lesson.Fields().ToDictionary(key=>key,key=>key);
                    if(lesson.RehearseFields(initial,example)!=sample.Text){info.Text="The example did not replay. Try again.";return;}
                    book.RememberLesson(lesson);view.DialogResult=true;
                }catch(ArgumentException ex){info.Text=ex.Message;}
                catch(Exception){info.Text="Could not save the recipe. Check storage.";}
            }));
            var grid=new System.Windows.Controls.Primitives.UniformGrid{Columns=2};
            var left=new DockPanel{Margin=Theme.After};DockTop(left,Ui.FieldLabel("Example"));left.Children.Add(sample);
            var right=new DockPanel{Margin=Theme.Before};DockTop(right,Ui.FieldLabel("Captured rules"));right.Children.Add(rules);
            grid.Children.Add(left);grid.Children.Add(right);pane.Children.Add(grid);
            if(view.ShowDialog()==true)Tell("Recipe saved. Open recipes to rehearse it.");
        }
        void ReviewRecipeSteps(Window parent,Notebook.Lesson recipe,List<Notebook.Lesson.StepResult> results){
            var view=Sheet("Review steps");view.Owner=parent;
            var pane=new DockPanel{Margin=Theme.WindowPad};view.Content=pane;
            DockTop(pane,Ui.Text("Review steps",Theme.SayLarge,Token.Ink));
            var last=results.Last();
            DockTop(pane,Ui.Note(last.Error==null?"Preview only. Return to recipes to rehearse and apply the full result.":
                last.Error+" No further steps ran. The draft is unchanged."));
            var list=Ui.Choice("Step to review",results.Select((s,i)=>Ui.Facts("Step "+(i+1)+" of "+recipe.Steps.Count,
                s.Error!=null?"Stopped":s.Before==s.After?"No change":"Changed")));
            DockTop(pane,list);
            var close=Ui.Secondary("Back to recipes","Back to recipes",delegate{view.Close();});
            close.IsCancel=true;close.Margin=Theme.Above;
            DockPanel.SetDock(close,Dock.Bottom);pane.Children.Add(close);
            var split=new System.Windows.Controls.Primitives.UniformGrid{Columns=2};pane.Children.Add(split);
            var left=new DockPanel{Margin=Theme.After};var right=new DockPanel{Margin=Theme.Before};
            split.Children.Add(left);split.Children.Add(right);
            var caption=Ui.FactLine();
            DockTop(left,Ui.FactLine("Before this step"));DockTop(right,caption);
            var before=ReadBox("Before this step","");
            var after=ReadBox("Result or stopped rule","");
            left.Children.Add(before);right.Children.Add(after);
            list.SelectionChanged+=delegate{
                int i=list.SelectedIndex;
                if(i<0)return;
                var result=results[i];
                caption.Text=result.Error==null?"After this step":"Rule that stopped";
                before.Text=result.Before;after.Text=result.After??recipe.Steps[i].ToString();
                before.ScrollToHome();after.ScrollToHome();
            };
            list.SelectedIndex=last.Error==null?0:results.Count-1;
            view.ShowDialog();
        }
        void UseRecipe(){
            var recipes=book.Recipes();
            var view=Sheet("Recipes");
            var pane=new DockPanel{Margin=Theme.WindowPad};view.Content=pane;
            if(recipes.Length==0){
                var empty=Ui.Note("Use teach to record an edit or import a recipe from a text file.");
                DockTop(pane,Ui.Text("Recipes",Theme.SayLarge,Token.Ink));
                DockTop(pane,empty);
                DockTop(pane,Ui.Secondary("Import","Import recipe",delegate{ImportRecipe(view,empty);}));
                view.ShowDialog();return;
            }
            var names=Ui.Choice("Choose a recipe",recipes.Select(r=>r.Name));
            DockTop(pane,Ui.Text("Recipes",Theme.SayLarge,Token.Ink));DockTop(pane,names);
            var fields=new StackPanel();
            var inputs=new Dictionary<string,TextBox>();
            var fieldArea=ScrollArea(fields);fieldArea.MaxHeight=2*Theme.AreaHeight;
            DockTop(pane,fieldArea);
            var steps=ReadBox("Steps","");
            var info=Ui.Note("Preview all changes before applying them to this draft.");
            names.SelectionChanged+=delegate{
                inputs.Clear();fields.Children.Clear();fieldArea.ScrollToTop();
                if(names.SelectedIndex<0)return;
                var recipe=recipes[names.SelectedIndex];
                steps.Text=recipe.Describe();
                info.Text="Preview all changes before applying them to this draft.";
                try{
                    foreach(string key in recipe.Fields()){
                        bool find=recipe.Steps.Any(step=>step.Before!=null && step.Before.Contains(key));
                        bool write=recipe.Steps.Any(step=>step.After.Contains(key));
                        string label=(find && !write?"Find ":"Value for ")+key;
                        // A clipped paste could match a different original line.
                        // Validate the full field at rehearsal, before any edit.
                        var box=Ui.TextField(label,0);
                        box.AcceptsReturn=true;box.MaxHeight=Theme.AreaHeight;
                        box.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;
                        inputs.Add(key,box);
                        fields.Children.Add(Ui.Field(label,box));
                    }
                }catch(ArgumentException ex){info.Text=ex.Message;}
            };
            names.SelectedIndex=0;
            var bottom=new StackPanel();DockPanel.SetDock(bottom,Dock.Bottom);pane.Children.Add(bottom);
            var buttons=new WrapPanel{Margin=Theme.Above};bottom.Children.Add(buttons);bottom.Children.Add(info);
            Func<Dictionary<string,string>> values=()=>inputs.ToDictionary(pair=>pair.Key,pair=>pair.Value.Text);
            buttons.Children.Add(Ui.Primary("Rehearse","Rehearse",delegate{
                var recipe=recipes[names.SelectedIndex];
                string before=editor.Text;
                try{
                    var after=recipe.RehearseFields(before,values());
                    if(after==before){info.Text="This recipe makes no changes.";return;}
                    if(Compare("Review recipe",title.Text,before,title.Text,after,"Apply to draft",view) && editor.Text==before){
                        view.Close();
                        editor.SelectAll();editor.SelectedText=after;editSource="Recipe";
                        Tell("Applied to the draft. Save to keep this version.");
                    }
                }catch(ArgumentException ex){info.Text=ex.Message;}
            }));
            buttons.Children.Add(Ui.Secondary("Review steps","Preview each recipe step without applying it",delegate{
                var recipe=recipes[names.SelectedIndex];
                try{ReviewRecipeSteps(view,recipe,recipe.ReviewSteps(editor.Text,values()));}
                catch(ArgumentException ex){info.Text=ex.Message;}
            }));
            buttons.Children.Add(Ui.Plain("Delete recipe","Delete recipe",delegate{
                if(MessageBox.Show(view,"Delete this recipe?",Title,MessageBoxButton.YesNo,MessageBoxImage.Question,
                    MessageBoxResult.No)!=MessageBoxResult.Yes)return;
                try{book.ForgetLesson(recipes[names.SelectedIndex].Name);view.Close();Tell("Recipe deleted.");}
                catch(Exception){info.Text="Could not delete the recipe.";}
            }));
            buttons.Children.Add(Ui.Plain("Import","Import recipe",delegate{ImportRecipe(view,info);}));
            buttons.Children.Add(Ui.Plain("Export","Export recipe",delegate{ExportRecipe(view,recipes[names.SelectedIndex],info);}));
            pane.Children.Add(steps);
            view.ShowDialog();
        }
    }
}
